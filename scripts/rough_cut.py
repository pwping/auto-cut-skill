#!/usr/bin/env python3
"""
第 1 步：口播精剪脚本（波形谷底吸附 + 防废词复活留白 + 按需纯线性提亮与温和降噪）
功能：
1. 读取保留时间段 JSON（keep_segments.json）
2. 波形能量谷底自动吸附（默认开启）：自动保住句首/句尾字不硬切，同时绝不跨过谷底吃回相邻待删废话
3. 非对称呼吸感留白（句首默认 50ms、句尾默认 120ms），且严格尊重相邻切除间隔，绝不会把已删除的短废词/卡壳重新合并复活
4. 每个剪辑点施加 20ms 音频淡入淡出，消除切口“啪嗒”爆音
5. 智能按需纯线性音量提亮：过滤长静音后测量真实人声响度，仅在声音偏小（< -19 LUFS）时纯线性提亮至 -17 LUFS（+ 全版本兼容线性 alimiter=0.841 防削波）
6. 智能按需环境降噪（--denoise auto|on|off）：按实测静音底噪自适应温和参数，干净录音绝不强加频域降噪
7. 兼容 VFR 手机录屏防音画漂移、长视频无损音频分批拼接防二次有损与 OOM
8. 默认版本号递增命名（精剪口播-video.mp4 -> -1.mp4 -> -2.mp4）绝不覆盖历史版本；支持 --overwrite / --output 用于未交付草稿自检返工
"""

import argparse
import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# -1.5 dB 对应的线性峰值上限（10 ** (-1.5 / 20) ≈ 0.8414），兼容所有 FFmpeg 版本
ALIMITER_LIMIT_LINEAR = 0.841


def probe_media(input_path: Path) -> Dict[str, Any]:
    """返回媒体基础信息：总时长、是否含视频流、源视频平均帧率、音视频起始时间偏移（用于消除手机 VFR 偏移）。"""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration,start_time:stream=codec_type,avg_frame_rate,r_frame_rate,start_time",
        "-of",
        "json",
        str(input_path),
    ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    info = json.loads(proc.stdout)
    duration = float(info["format"]["duration"])
    streams = info.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    has_video = video_stream is not None
    fps: Optional[float] = None
    if video_stream:
        for key in ("avg_frame_rate", "r_frame_rate"):
            raw = str(video_stream.get(key, "") or "")
            if "/" in raw:
                num, den = raw.split("/", 1)
                try:
                    n, d = float(num), float(den)
                    if d > 0 and n > 0:
                        val = n / d
                        if 10.0 <= val <= 120.0:
                            fps = round(val, 3)
                            break
                except ValueError:
                    pass

    def _parse_start(st: Optional[Dict[str, Any]]) -> float:
        if not st:
            return 0.0
        try:
            v = float(st.get("start_time", 0.0) or 0.0)
            return v if math.isfinite(v) and v >= 0.0 else 0.0
        except (TypeError, ValueError):
            return 0.0

    audio_start_time = _parse_start(audio_stream)
    video_start_time = _parse_start(video_stream)
    format_start_time = _parse_start({"start_time": info.get("format", {}).get("start_time", 0.0)})
    # FFmpeg 默认会把整个文件的起始时间（format start_time）平移到 0；
    # Whisper 时间戳以音频第 0 个采样为 0，所以真正需要的偏移是 音频起点 - 文件起点，
    # 若直接用音频起点（两路流都不从 0 开始时）会让全部切点整体后移，造成吞尾字、残留上一句。
    audio_start_time = max(0.0, audio_start_time - format_start_time) if audio_stream else 0.0
    return {
        "duration": duration,
        "has_video": has_video,
        "fps": fps,
        "audio_start_time": round(audio_start_time, 4),
        "video_start_time": round(video_start_time, 4),
    }


def detect_best_video_codec(requested: str) -> str:
    """
    跨平台硬件编码器自动探测（绝不写死某台机器）：
    - 非 auto 时原样返回用户指定编码器；
    - auto 时按当前系统优先级逐个用 0.1s 极简测试帧实测可用硬编，全不可用时优雅回退 libx264。
    """
    if requested and requested.lower() != "auto":
        return requested

    if sys.platform == "darwin":
        candidates = ["h264_videotoolbox"]
    elif sys.platform == "win32":
        candidates = ["h264_nvenc", "h264_qsv", "h264_amf", "h264_mf"]
    else:
        candidates = ["h264_nvenc", "h264_qsv", "h264_vaapi"]

    for enc in candidates:
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=black:s=640x360:r=30:d=0.1",
                    "-c:v",
                    enc,
                    "-f",
                    "null",
                    "-",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
            )
            if proc.returncode == 0:
                return enc
        except Exception:
            continue
    return "libx264"


def supports_fps_mode() -> bool:
    """检测当前 FFmpeg 是否支持 -fps_mode（5.1+），否则回退 -vsync。"""
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-h", "full"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return "-fps_mode" in (proc.stdout or "")
    except Exception:
        return False


def detect_filter_complex_script_flag() -> str:
    """
    全版本兼容探测滤镜脚本参数：
    - FFmpeg 7.0+ 引入并推荐 `-/filter_complex <file>`，FFmpeg 9.x 已彻底移除旧的 `-filter_complex_script`；
    - 老版本 FFmpeg 4/5/6 自动回退 `-filter_complex_script`。
    """
    tf_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write("[0:a]anull[aout]")
            tf_path = tf.name
        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=0.05",
                "-/filter_complex",
                tf_path,
                "-map",
                "[aout]",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=6,
        )
        if proc.returncode == 0:
            return "-/filter_complex"
    except Exception:
        pass
    finally:
        if tf_path and os.path.exists(tf_path):
            os.remove(tf_path)
    return "-filter_complex_script"


def parse_silence_spans(
    log_text: str,
    total_duration: Optional[float] = None,
    min_dur: float = 0.0,
) -> List[Tuple[float, float]]:
    """
    按顺序可靠解析 FFmpeg silencedetect 日志，避免 zip(starts, ends) 在片尾静音未闭合时错位或漏检。
    """
    spans: List[Tuple[float, float]] = []
    cur_start: Optional[float] = None
    for line in log_text.splitlines():
        m_start = re.search(r"silence_start:\s*(-?\d+(?:\.\d+)?)", line)
        if m_start:
            cur_start = max(0.0, float(m_start.group(1)))
            continue
        m_end = re.search(r"silence_end:\s*(-?\d+(?:\.\d+)?)", line)
        if m_end:
            end_val = max(0.0, float(m_end.group(1)))
            start_val = cur_start if cur_start is not None else 0.0
            if end_val - start_val >= min_dur:
                spans.append((start_val, end_val))
            cur_start = None
    # 片尾处于持续静音时，FFmpeg 往往只输出 silence_start 而无 silence_end
    if cur_start is not None and total_duration is not None and total_duration > cur_start:
        if total_duration - cur_start >= min_dur:
            spans.append((cur_start, total_duration))
    return spans


def analyze_audio(
    input_path: Path,
    total_duration: Optional[float] = None,
    silence_threshold_db: float = -35.0,
) -> Dict[str, Optional[float]]:
    """
    分析原片有效语音响度 (LUFS，自动剥离 >0.45s 长停顿防止沉默拉低均值)、峰值 (dB) 以及静音段底噪 (dB)。
    单遍静音检测同步拿到 >=0.20s 停顿（优先选 >=0.35s），避免重复解码原片。
    """
    # 第 1 遍：检测静音段 + 峰值（一次扫描同时覆盖 0.20s 与 0.35s 静音）
    p_sil = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(input_path),
            "-vn",
            "-af",
            f"volumedetect,silencedetect=n={silence_threshold_db}dB:d=0.20",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    max_matches = re.findall(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", p_sil.stderr)
    mean_matches = re.findall(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", p_sil.stderr)
    max_db = float(max_matches[-1]) if max_matches else None
    mean_db = float(mean_matches[-1]) if mean_matches else None

    spans = parse_silence_spans(p_sil.stderr, total_duration=total_duration, min_dur=0.20)
    long_spans = [sp for sp in spans if sp[1] - sp[0] >= 0.35]
    cand_spans = long_spans if long_spans else spans
    best_span: Optional[Tuple[float, float]] = max(cand_spans, key=lambda x: x[1] - x[0]) if cand_spans else None

    # 测量去长静音后的有效语音响度，避免原片大量思考停顿拉低 LUFS 误触发增益
    p_lufs = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(input_path),
            "-vn",
            "-af",
            f"silenceremove=stop_periods=-1:stop_duration=0.45:stop_threshold={silence_threshold_db}dB,ebur128",
            "-f",
            "null",
            "-",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lufs_matches = re.findall(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", p_lufs.stderr, flags=re.M)
    integrated_lufs = float(lufs_matches[-1]) if lufs_matches else None
    # 若去静音后音频太短导致 ebur128 返回 -70 LUFS 或空值，回退全片测量
    if integrated_lufs is None or integrated_lufs <= -60.0:
        p_fb = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-i",
                str(input_path),
                "-vn",
                "-af",
                "ebur128",
                "-f",
                "null",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        fb_matches = re.findall(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", p_fb.stderr, flags=re.M)
        if fb_matches:
            integrated_lufs = float(fb_matches[-1])

    noise_floor_db: Optional[float] = None
    if best_span is not None:
        s, e = best_span
        margin = min(0.05, (e - s) * 0.2)
        s_in = s + margin
        e_in = min(e - margin, s_in + 1.5)
        if e_in - s_in >= 0.12:
            p_nf = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-ss",
                    f"{s_in:.3f}",
                    "-to",
                    f"{e_in:.3f}",
                    "-i",
                    str(input_path),
                    "-vn",
                    "-af",
                    "volumedetect",
                    "-f",
                    "null",
                    "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            nf_match = re.findall(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", p_nf.stderr)
            if nf_match:
                noise_floor_db = float(nf_match[-1])

    return {
        "integrated_lufs": integrated_lufs,
        "mean_db": mean_db,
        "max_db": max_db,
        "noise_floor_db": noise_floor_db,
    }


def next_version_path(output_dir: Path, base_name: str = "精剪口播-video", ext: str = ".mp4") -> Path:
    """生成不覆盖历史版本的递增路径。"""
    first = output_dir / f"{base_name}{ext}"
    if not first.exists():
        return first
    idx = 1
    while True:
        candidate = output_dir / f"{base_name}-{idx}{ext}"
        if not candidate.exists():
            return candidate
        idx += 1


def extract_rms_envelope_db(input_path: Path, frame_ms: int = 10) -> Tuple[List[float], float]:
    """
    用 FFmpeg 解码单声道 16kHz PCM，计算每 frame_ms (10ms) 一帧的平滑 RMS 能量包络 (dBFS)。
    优先使用 numpy 或标准库 C 扩展 audioop 加速，避免纯 Python 采样循环卡慢。
    """
    sample_rate = 16000
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "s16le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    raw_bytes = proc.stdout
    if not raw_bytes:
        return [], -35.0

    frame_samples = max(1, int(sample_rate * frame_ms / 1000))
    raw_db: List[float] = []

    # 优先 numpy 矢量化（10 分钟音频 < 20ms）
    used_fast_path = False
    try:
        import numpy as np  # type: ignore

        samples = np.frombuffer(raw_bytes, dtype="<i2").astype(np.float32) / 32768.0
        n_full = len(samples) // frame_samples
        if n_full > 0:
            blocks = samples[: n_full * frame_samples].reshape(n_full, frame_samples)
            rms_arr = np.sqrt(np.mean(blocks * blocks, axis=1))
            db_arr = np.where(rms_arr > 1e-5, 20.0 * np.log10(np.maximum(rms_arr, 1e-5)), -90.0)
            raw_db = db_arr.tolist()
        rem = samples[n_full * frame_samples :]
        if len(rem) > 0:
            rms_rem = float(np.sqrt(np.mean(rem * rem)))
            raw_db.append(20.0 * math.log10(rms_rem) if rms_rem > 1e-5 else -90.0)
        used_fast_path = True
    except Exception:
        pass

    if not used_fast_path:
        # 次选 Python C 标准库 audioop.rms（Python <= 3.12）
        try:
            import audioop  # type: ignore

            frame_bytes = frame_samples * 2
            mv = memoryview(raw_bytes)
            total_b = len(mv)
            for off in range(0, total_b, frame_bytes):
                chunk = mv[off : off + frame_bytes]
                if len(chunk) < 2:
                    break
                if len(chunk) % 2 == 1:
                    chunk = chunk[:-1]
                rms = audioop.rms(chunk, 2) / 32768.0
                raw_db.append(20.0 * math.log10(rms) if rms > 1e-5 else -90.0)
            used_fast_path = True
        except Exception:
            pass

    if not used_fast_path:
        pcm = array.array("h")
        pcm.frombytes(raw_bytes)
        if sys.byteorder == "big":
            pcm.byteswap()
        total = len(pcm)
        for offset in range(0, total, frame_samples):
            chunk = pcm[offset : offset + frame_samples]
            if not chunk:
                break
            sq_sum = sum(s * s for s in chunk)
            rms = math.sqrt(sq_sum / len(chunk)) / 32768.0
            raw_db.append(20.0 * math.log10(rms) if rms > 1e-5 else -90.0)

    if not raw_db:
        return [], -35.0

    # 3 帧 (30ms) 轻量滑动平均，抑制单帧瞬时毛刺
    smooth_db: List[float] = []
    n = len(raw_db)
    for i in range(n):
        lo = max(0, i - 1)
        hi = min(n, i + 2)
        smooth_db.append(sum(raw_db[lo:hi]) / (hi - lo))

    sorted_db = sorted(smooth_db)
    floor_ref = sorted_db[int(n * 0.15)]
    speech_ref = sorted_db[int(n * 0.85)]
    voice_thresh = max(floor_ref + 8.0, speech_ref - 18.0)
    voice_thresh = max(-48.0, min(-22.0, voice_thresh))
    return smooth_db, voice_thresh


def snap_segments_to_valleys(
    raw_segments: List[Dict[str, Any]],
    envelope_db: List[float],
    voice_thresh_db: float,
    total_duration: float,
    frame_ms: int = 10,
    snap_start_max: float = 0.20,
    snap_end_max: float = 0.35,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    将落在人声发声中途的起止切点自动吸附至邻近静音谷底，根治句首/句尾硬切吞字，
    使用已更新的前段终点作为下界防止越界重叠，并记录已吸附标记避免后续留白再次越过谷底吃进废话。
    """
    if not envelope_db or not raw_segments:
        return raw_segments, 0

    step = frame_ms / 1000.0
    n_frames = len(envelope_db)

    def sec_to_idx(sec: float) -> int:
        return max(0, min(n_frames - 1, int(round(sec / step))))

    ordered = sorted(raw_segments, key=lambda x: float(x["start"]))
    snapped: List[Dict[str, Any]] = []
    adjusted_count = 0

    for idx, seg in enumerate(ordered):
        s = max(0.0, float(seg["start"]))
        e = min(total_duration, float(seg["end"]))
        if e <= s:
            continue

        # 使用前一段实际吸附后的终点作为防重叠下界
        prev_e = float(snapped[-1]["end"]) if snapped else 0.0
        prev_orig_e = float(ordered[idx - 1]["end"]) if idx > 0 else 0.0
        next_s = float(ordered[idx + 1]["start"]) if idx + 1 < len(ordered) else total_duration

        new_s = s
        new_e = e
        start_snapped = False
        end_snapped = False

        is_first = idx == 0
        is_last = idx == len(ordered) - 1

        # 1. 起点吸附：
        #    - 普通句段：若起点处于明显发声中，向前搜索最近的低能量谷底保住句首字；
        #    - 全片首段（is_first）：即使起点恰好落在首字前的字间短闭塞或 Whisper 标晚，
        #      也向前扫描（最多 0.40s）跨越 ≤0.18s 的短间隙，直至真正片头静音（连续静音 ≥0.18s），
        #      彻底避免吞掉全片开头第一个字（且不会跨越长停顿吃进片头试麦废话）。
        s_idx = sec_to_idx(s)
        if is_first:
            min_s_limit = max(0.0, s - max(snap_start_max, 0.40))
            lo_idx = sec_to_idx(min_s_limit)
            min_quiet_frames = max(1, int(round(0.18 / step)))
            quiet_run = 0
            last_voice_idx: Optional[int] = s_idx if envelope_db[s_idx] > voice_thresh_db else None
            for i in range(s_idx, lo_idx - 1, -1):
                if envelope_db[i] > voice_thresh_db:
                    last_voice_idx = i
                    quiet_run = 0
                else:
                    quiet_run += 1
                    if quiet_run >= min_quiet_frames:
                        break
            if last_voice_idx is not None:
                # 停在最靠前的有效发声帧之前 1~4 帧的低能量谷底
                valley_lo = max(lo_idx, last_voice_idx - 4)
                best_i = min(range(valley_lo, last_voice_idx + 1), key=lambda k: envelope_db[k])
                if best_i < s_idx:
                    new_s = best_i * step
                    start_snapped = True
            if abs(new_s - s) >= 0.015:
                adjusted_count += 1
        elif envelope_db[s_idx] > voice_thresh_db:
            gap_prev = max(0.0, s - prev_orig_e) if idx > 0 else s
            # 绝不越过前段与本段之间的中点，避免把前段待删废词拉回来
            safe_prev_floor = max(prev_e + 0.02, prev_orig_e + gap_prev * 0.45) if idx > 0 else 0.0
            min_s_limit = max(0.0, s - snap_start_max, safe_prev_floor)
            lo_idx = sec_to_idx(min_s_limit)
            found_valley = None
            for i in range(s_idx, lo_idx - 1, -1):
                if envelope_db[i] <= voice_thresh_db:
                    best_i = i
                    for j in range(i, max(lo_idx, i - 4) - 1, -1):
                        if envelope_db[j] < envelope_db[best_i]:
                            best_i = j
                    found_valley = best_i
                    break
            if found_valley is not None:
                new_s = found_valley * step
                start_snapped = True
            elif lo_idx < s_idx:
                best_i = min(range(lo_idx, s_idx + 1), key=lambda k: envelope_db[k])
                if envelope_db[best_i] < envelope_db[s_idx] - 3.0:
                    new_s = best_i * step
                    start_snapped = True
            if abs(new_s - s) >= 0.015:
                adjusted_count += 1

        # 2. 终点吸附：
        #    - 普通句段：若终点处于明显发声中，向后搜索直至尾音落入谷底；
        #    - 全片尾段（is_last）：即使 Whisper 尾时间戳偏早并恰好落在字间短闭塞（如 50~180ms 辅音停顿），
        #      也向后扫描（最多 1.00s）跨越 ≤0.25s 的字间短间隙，直至真正句末静音（连续静音 ≥0.25s），
        #      彻底避免吞掉全片最后一个字（同时遇到 ≥0.25s 静音立即停住，绝不吃进后面隔着停顿的废话）。
        e_idx = sec_to_idx(e)
        if is_last:
            max_e_limit = min(total_duration, e + max(snap_end_max, 1.00))
            hi_idx = sec_to_idx(max_e_limit)
            min_quiet_frames = max(1, int(round(0.25 / step)))
            quiet_run = 0
            last_voice_idx = e_idx if envelope_db[e_idx] > voice_thresh_db else None
            for i in range(e_idx, hi_idx + 1):
                if envelope_db[i] > voice_thresh_db:
                    last_voice_idx = i
                    quiet_run = 0
                else:
                    quiet_run += 1
                    if quiet_run >= min_quiet_frames:
                        break
            if last_voice_idx is not None:
                # 停在最后有效发声帧之后 1~6 帧的低能量谷底
                valley_hi = min(hi_idx, last_voice_idx + 6)
                best_i = min(range(last_voice_idx, valley_hi + 1), key=lambda k: envelope_db[k])
                if best_i > e_idx:
                    new_e = best_i * step
                    end_snapped = True
            if abs(new_e - e) >= 0.015:
                adjusted_count += 1
        elif envelope_db[e_idx] > voice_thresh_db:
            gap_next = max(0.0, next_s - e) if idx + 1 < len(ordered) else (total_duration - e)
            safe_next_ceil = min(next_s - 0.02, e + gap_next * 0.55) if idx + 1 < len(ordered) else total_duration
            max_e_limit = min(total_duration, e + snap_end_max, max(e, safe_next_ceil))
            hi_idx = sec_to_idx(max_e_limit)
            found_valley = None
            for i in range(e_idx, hi_idx + 1):
                if envelope_db[i] <= voice_thresh_db:
                    best_i = i
                    for j in range(i + 1, min(hi_idx, i + 6) + 1):
                        if envelope_db[j] > voice_thresh_db:
                            break
                        if envelope_db[j] < envelope_db[best_i]:
                            best_i = j
                    found_valley = best_i
                    break
            if found_valley is not None:
                new_e = found_valley * step
                end_snapped = True
            elif hi_idx > e_idx:
                best_i = min(range(e_idx, hi_idx + 1), key=lambda k: envelope_db[k])
                if envelope_db[best_i] < envelope_db[e_idx] - 3.0:
                    new_e = best_i * step
                    end_snapped = True
            if abs(new_e - e) >= 0.015:
                adjusted_count += 1

        item = dict(seg)
        item["start"] = round(new_s, 3)
        item["end"] = round(max(new_s + 0.05, new_e), 3)
        item["_orig_start"] = round(s, 3)
        item["_orig_end"] = round(e, 3)
        item["_start_snapped"] = start_snapped
        item["_end_snapped"] = end_snapped
        snapped.append(item)

    return snapped, adjusted_count


def normalize_segments(
    raw_segments: List[Dict[str, Any]],
    total_duration: float,
    pad_start: float,
    pad_end: float,
    merge_gap: float = 0.02,
) -> List[Tuple[float, float]]:
    """
    应用非对称呼吸感留白与边界钳制，同时严格保护刻意切除的短废词间隔：
    1. 已吸附到静音谷底的切点仅加极轻安全余量（避免越过谷底吃进废话）；
    2. 若相邻两段原始区间之间存在明确切除间隔（> merge_gap），绝不因留白把两段合并复活废词，
       而是按比例钳制留白并始终保留隔离切口；
    3. 仅合并输入本身重叠或几乎无缝（<= merge_gap）的相邻区间。
    """
    ordered = sorted(
        (seg for seg in raw_segments if float(seg["end"]) - float(seg["start"]) > 0.05),
        key=lambda x: float(x["start"]),
    )
    if not ordered:
        raise ValueError("保留区间列表为空或全部无效，无法剪辑。")

    n = len(ordered)
    result: List[Tuple[float, float]] = []

    for idx, seg in enumerate(ordered):
        s_cur = max(0.0, float(seg["start"]))
        e_cur = min(total_duration, float(seg["end"]))
        orig_s = float(seg.get("_orig_start", s_cur))
        orig_e = float(seg.get("_orig_end", e_cur))

        # 已吸附到谷底的切点仅加极轻呼吸余量，防止重新跨过谷底吃进待删词
        # 吸附后的切点已落在静音谷底，向静音里多留一点呼吸余量不会吃进废词（相邻间隔另有比例钳制），
        # 严禁缩短句尾留白，否则 Whisper 偏早的词尾时间戳会导致吞掉最后一个字；
        # 全片首段与全片尾段适当放宽起止呼吸余量，杜绝开头吃半字或结尾急促截断。
        eff_pad_s = max(pad_start, 0.12) if idx == 0 else pad_start
        eff_pad_e = max(pad_end, 0.22) if idx == n - 1 else pad_end

        # 检查与上一段的原始间隔，防止向左扩 pad 吃进已删废词
        if idx > 0:
            prev_orig_e = float(ordered[idx - 1].get("_orig_end", ordered[idx - 1]["end"]))
            prev_gap = orig_s - prev_orig_e
            if prev_gap > merge_gap:
                # 刻意切除区间：最多向右留出至多 35% 的间隔（保证至少留出切口不吞并）
                max_left_pad = max(0.0, (s_cur - prev_orig_e) * 0.35)
                eff_pad_s = min(eff_pad_s, max_left_pad)

        # 检查与下一段的原始间隔，防止向右扩 pad 吃进已删废词
        if idx + 1 < n:
            next_orig_s = float(ordered[idx + 1].get("_orig_start", ordered[idx + 1]["start"]))
            next_gap = next_orig_s - orig_e
            if next_gap > merge_gap:
                max_right_pad = max(0.0, (next_orig_s - e_cur) * 0.45)
                eff_pad_e = min(eff_pad_e, max_right_pad)

        s_final = max(0.0, s_cur - eff_pad_s)
        e_final = min(total_duration, e_cur + eff_pad_e)

        if result:
            prev_s, prev_e = result[-1]
            prev_orig_e = float(ordered[idx - 1].get("_orig_end", ordered[idx - 1]["end"]))
            orig_gap = orig_s - prev_orig_e
            if orig_gap <= merge_gap:
                # 原始区间本身就相连或重叠 -> 正常合并
                result[-1] = (prev_s, max(prev_e, e_final))
                continue
            # 原始区间存在刻意切除间隔 -> 严禁合并，若仍轻微触碰则强制拉开至少 0.01s 切口
            if s_final <= prev_e:
                mid = (prev_e + s_final) / 2.0
                safe_prev_e = max(prev_s + 0.05, min(prev_e, mid - 0.005))
                safe_cur_s = min(e_final - 0.05, max(s_final, mid + 0.005))
                result[-1] = (prev_s, safe_prev_e)
                s_final = safe_cur_s

        if e_final - s_final > 0.05:
            result.append((round(s_final, 3), round(e_final, 3)))

    if not result:
        raise ValueError("保留区间列表为空或全部无效，无法剪辑。")
    return result


def build_filter_complex(
    segments: List[Tuple[float, float]],
    has_video: bool,
    fade: float,
    audio_filters: List[str],
    audio_start_offset: float = 0.0,
) -> str:
    """
    构建剪辑 filter_complex：
    Whisper 与 PCM 包络均以音频流第 0 采样点为 0.000s，而手机 VFR 原片可能存在非零 audio start_time；
    统一将切点平移至容器时间轴 (audio_start_offset + start/end)，消除音视频与转写时间戳偏移。
    """
    lines: List[str] = []
    concat_inputs: List[str] = []
    offset = max(0.0, float(audio_start_offset or 0.0))

    for idx, (start, end) in enumerate(segments):
        s_abs = start + offset
        e_abs = end + offset
        dur = max(0.05, e_abs - s_abs)
        safe_fade = min(fade, dur / 4.0)
        fade_out_start = max(0.0, dur - safe_fade)

        if has_video:
            lines.append(
                f"[0:v]trim=start={s_abs:.3f}:end={e_abs:.3f},setpts=PTS-STARTPTS[v{idx}];"
            )
            concat_inputs.append(f"[v{idx}]")

        lines.append(
            f"[0:a]atrim=start={s_abs:.3f}:end={e_abs:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={safe_fade:.3f},"
            f"afade=t=out:st={fade_out_start:.3f}:d={safe_fade:.3f}[a{idx}];"
        )
        concat_inputs.append(f"[a{idx}]")

    n = len(segments)
    v_flag = 1 if has_video else 0
    out_tags = "[vcat][acat]" if has_video else "[acat]"
    lines.append(f"{''.join(concat_inputs)}concat=n={n}:v={v_flag}:a=1{out_tags};")

    if audio_filters:
        lines.append(f"[acat]{','.join(audio_filters)}[aout]")
    else:
        lines.append("[acat]anull[aout]")

    return "\n".join(lines)


def build_video_encode_args(
    video_codec: str,
    preset: str,
    crf: int,
    use_fps_mode: bool,
    target_fps: Optional[float],
) -> List[str]:
    enc: List[str] = ["-c:v", video_codec]
    if video_codec != "h264_vaapi":
        enc += ["-pix_fmt", "yuv420p"]

    if video_codec in ("libx264", "libx265"):
        enc += ["-preset", preset, "-crf", str(crf)]
    elif video_codec == "h264_nvenc":
        enc += ["-preset", "p4", "-rc", "vbr", "-cq", str(max(16, crf + 1)), "-b:v", "0"]
    elif video_codec == "h264_qsv":
        enc += ["-preset", "fast", "-global_quality", str(max(18, crf + 2))]
    elif video_codec == "h264_amf":
        enc += ["-quality", "balanced", "-rc", "cqp", "-qp_i", str(crf + 1), "-qp_p", str(crf + 2)]
    elif video_codec == "h264_videotoolbox":
        enc += ["-q:v", "65"]
    elif video_codec == "h264_mf":
        enc += ["-rate_control", "quality", "-quality", "80"]
    elif preset:
        enc += ["-preset", preset]

    if use_fps_mode:
        enc += ["-fps_mode", "cfr"]
    else:
        enc += ["-vsync", "cfr"]
    if target_fps:
        enc += ["-r", f"{target_fps:g}"]
    enc += ["-movflags", "+faststart"]
    return enc


def render_single_pass(
    input_path: Path,
    output_path: Path,
    segments: List[Tuple[float, float]],
    has_video: bool,
    fade: float,
    audio_filters: List[str],
    args: argparse.Namespace,
    video_codec: str,
    use_fps_mode: bool,
    target_fps: Optional[float],
    audio_start_offset: float = 0.0,
    lossless_audio: bool = False,
) -> str:
    """渲染单遍剪辑；若自动选中的硬件编码器在实际编码时遇驱动/规格不兼容，自动回退 libx264 兜底。"""
    filter_graph = build_filter_complex(
        segments=segments,
        has_video=has_video,
        fade=fade,
        audio_filters=audio_filters,
        audio_start_offset=audio_start_offset,
    )
    compact_graph = filter_graph.replace("\n", "")
    filter_script_path: Optional[str] = None
    if len(compact_graph) > 4000:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write(filter_graph)
            filter_script_path = tf.name

    def _run_with_codec(codec_name: str) -> None:
        cmd = ["ffmpeg", "-y", "-hide_banner", "-i", str(input_path)]
        if filter_script_path:
            cmd += [detect_filter_complex_script_flag(), filter_script_path]
        else:
            cmd += ["-filter_complex", compact_graph]
        if has_video:
            cmd += ["-map", "[vcat]", "-map", "[aout]"]
            cmd += build_video_encode_args(codec_name, args.preset, args.crf, use_fps_mode, target_fps)
        else:
            cmd += ["-map", "[aout]"]
        if lossless_audio:
            cmd += ["-ar", "48000", "-c:a", "pcm_s16le", str(output_path)]
        elif output_path.suffix.lower() == ".mp3":
            cmd += ["-ar", "48000", "-c:a", "libmp3lame", "-b:a", args.audio_bitrate, str(output_path)]
        else:
            cmd += ["-ar", "48000", "-c:a", "aac", "-b:a", args.audio_bitrate, str(output_path)]
        subprocess.run(cmd, check=True)

    try:
        try:
            _run_with_codec(video_codec)
            return video_codec
        except subprocess.CalledProcessError:
            if has_video and video_codec != "libx264":
                print(
                    f"[rough_cut] 硬件编码器 {video_codec} 编码失败，自动回退至 libx264 软编兜底...",
                    file=sys.stderr,
                    flush=True,
                )
                _run_with_codec("libx264")
                return "libx264"
            raise
    finally:
        if filter_script_path and os.path.exists(filter_script_path):
            os.remove(filter_script_path)


def render_batched(
    input_path: Path,
    output_path: Path,
    segments: List[Tuple[float, float]],
    has_video: bool,
    fade: float,
    audio_filters: List[str],
    args: argparse.Namespace,
    video_codec: str,
    use_fps_mode: bool,
    target_fps: Optional[float],
    audio_start_offset: float = 0.0,
    batch_size: int = 25,
) -> str:
    """
    分段较多时分批剪辑再拼接，中间文件使用无损 PCM 音频（.mkv / .wav）封装，
    仅在最终合并一步统一施加音频滤镜并编码一次 AAC/MP3，杜绝二次有损压缩与 AAC priming delay 咔哒声。
    """
    tmp_dir = Path(tempfile.mkdtemp(prefix="autocut_batch_"))
    active_codec = video_codec
    try:
        part_files: List[Path] = []
        ext = ".mkv" if has_video else ".wav"
        for b_idx in range(0, len(segments), batch_size):
            chunk = segments[b_idx : b_idx + batch_size]
            part_path = tmp_dir / f"part_{b_idx // batch_size:03d}{ext}"
            active_codec = render_single_pass(
                input_path=input_path,
                output_path=part_path,
                segments=chunk,
                has_video=has_video,
                fade=fade,
                audio_filters=[],
                args=args,
                video_codec=active_codec,
                use_fps_mode=use_fps_mode,
                target_fps=target_fps,
                audio_start_offset=audio_start_offset,
                lossless_audio=True,
            )
            part_files.append(part_path)

        concat_list = tmp_dir / "concat.txt"
        concat_lines = [f"file '{p.as_posix()}'" for p in part_files]
        concat_list.write_text("\n".join(concat_lines), encoding="utf-8")

        cmd = ["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(concat_list)]
        if has_video:
            cmd += ["-c:v", "copy", "-movflags", "+faststart"]
        if audio_filters:
            cmd += ["-af", ",".join(audio_filters)]
        if output_path.suffix.lower() == ".mp3":
            cmd += ["-ar", "48000", "-c:a", "libmp3lame", "-b:a", args.audio_bitrate, str(output_path)]
        else:
            cmd += ["-ar", "48000", "-c:a", "aac", "-b:a", args.audio_bitrate, str(output_path)]
        subprocess.run(cmd, check=True)
        return active_codec
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="口播视频精剪脚本（波形谷底吸附、防废词复活留白、防爆音、按需纯线性提亮与自适应温和降噪）"
    )
    parser.add_argument("--input", required=True, help="原始口播视频路径")
    parser.add_argument("--segments", required=True, help="保留区间 JSON 文件路径")
    parser.add_argument("--output-dir", default=".", help="输出目录（默认当前工作目录）")
    parser.add_argument("--base-name", default="精剪口播-video", help="输出基础文件名")
    parser.add_argument("--output", default="", help="可选：显式指定输出文件路径（用于未交付草稿原地覆写）")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="覆盖 base-name 对应的未交付草稿文件而非递增版本号（仅限第 1 步交付前内部自检返工使用）",
    )
    parser.add_argument(
        "--audio-only",
        action="store_true",
        help="仅导出纯音频草稿（默认 .auto-cut-work/rough_cut_draft.mp3），用于渲染高清视频前秒速复听自检",
    )
    parser.add_argument("--pad-start", type=float, default=0.05, help="句首留白秒数（默认 0.05s，避开开口前吸气）")
    parser.add_argument("--pad-end", type=float, default=0.12, help="句尾留白秒数（默认 0.12s，保留尾音自然衰减）")
    parser.add_argument("--padding", type=float, default=None, help="可选：对称留白秒数（设置后覆盖 pad-start 与 pad-end）")
    parser.add_argument("--fade", type=float, default=0.02, help="切点防爆音淡入淡出秒数（建议 0.015-0.03）")
    parser.add_argument(
        "--target-lufs",
        type=float,
        default=-17.0,
        help="声音偏小时的纯线性提亮目标响度（默认 -17.0 LUFS，温和清晰不刺耳）",
    )
    parser.add_argument(
        "--quiet-threshold-lufs",
        type=float,
        default=-19.0,
        help="低于该有效语音响度才触发纯线性音量提亮（默认 -19.0 LUFS；高于此值则不放大）",
    )
    parser.add_argument("--max-gain-db", type=float, default=14.0, help="纯线性提亮最大增益上限 dB（默认 14.0）")
    parser.add_argument("--no-auto-gain", action="store_true", help="关闭声音偏小自动纯线性提亮")
    parser.add_argument(
        "--denoise",
        default="auto",
        choices=["auto", "on", "off"],
        help="环境底噪清理模式：auto=仅在检测到明显环境底噪时自适应温和降噪，on=强制温和降噪，off=关闭",
    )
    parser.add_argument(
        "--denoise-threshold-db",
        type=float,
        default=-48.0,
        help="auto 模式下触发降噪的静音底噪阈值 dB（默认 -48.0）",
    )
    parser.add_argument(
        "--silence-threshold-db",
        type=float,
        default=-35.0,
        help="静音段检测阈值 dB（默认 -35.0）",
    )
    parser.add_argument(
        "--video-codec",
        default="auto",
        help="视频编码器（默认 auto 自动探测本机可用硬编 nvenc/qsv/amf/videotoolbox，无硬编回退 libx264）",
    )
    parser.add_argument("--preset", default="faster", help="软编视频预设（默认 faster，兼顾画质与速度）")
    parser.add_argument("--crf", type=int, default=18, help="画质 CRF 值（默认 18，仅 x264/x265 生效）")
    parser.add_argument("--audio-bitrate", default="192k", help="音频码率（默认 192k）")
    parser.add_argument("--fps", type=float, default=None, help="可选：锁定输出帧率（默认沿用原片帧率并转 CFR 防漂移）")
    parser.add_argument("--batch-threshold", type=int, default=35, help="分段数超过该值时启用分批拼接防 OOM（默认 35）")
    parser.add_argument("--no-snap", action="store_true", help="关闭切点波形能量谷底自动吸附（默认开启，防止硬切吞字）")
    parser.add_argument("--snap-start-max", type=float, default=0.20, help="起点向前回溯寻找静音谷底的最大秒数（默认 0.20s）")
    parser.add_argument("--snap-end-max", type=float, default=0.35, help="终点向后延展寻找尾音谷底的最大秒数（默认 0.35s）")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    segments_path = Path(args.segments).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        raise FileNotFoundError(f"找不到输入视频：{input_path}")
    if not segments_path.exists():
        raise FileNotFoundError(f"找不到保留区间文件：{segments_path}")

    pad_start = args.padding if args.padding is not None else args.pad_start
    pad_end = args.padding if args.padding is not None else args.pad_end

    raw_segments = json.loads(segments_path.read_text(encoding="utf-8"))
    media_info = probe_media(input_path)
    total_duration = float(media_info["duration"])
    has_video = False if args.audio_only else bool(media_info["has_video"])
    target_fps = args.fps if args.fps is not None else media_info["fps"]
    audio_start_offset = float(media_info.get("audio_start_time", 0.0) or 0.0)

    snapped_boundaries = 0
    snap_applied = False
    if not args.no_snap:
        envelope_db, voice_thresh_db = extract_rms_envelope_db(input_path)
        raw_segments, snapped_boundaries = snap_segments_to_valleys(
            raw_segments=raw_segments,
            envelope_db=envelope_db,
            voice_thresh_db=voice_thresh_db,
            total_duration=total_duration,
            snap_start_max=args.snap_start_max,
            snap_end_max=args.snap_end_max,
        )
        snap_applied = True

    segments = normalize_segments(raw_segments, total_duration, pad_start=pad_start, pad_end=pad_end)
    audio_stats = analyze_audio(
        input_path,
        total_duration=total_duration,
        silence_threshold_db=args.silence_threshold_db,
    )

    audio_filters: List[str] = []

    # 1. 环境音按需自适应温和清理（按实测底噪设定 nf，严禁写死 -25 导致人声金属毛刺）
    noise_floor = audio_stats["noise_floor_db"]
    apply_denoise = args.denoise == "on" or (
        args.denoise == "auto" and noise_floor is not None and noise_floor >= args.denoise_threshold_db
    )
    denoise_nf: Optional[float] = None
    if apply_denoise:
        if noise_floor is not None:
            denoise_nf = round(max(-55.0, min(-30.0, noise_floor + 2.0)), 1)
        else:
            denoise_nf = -38.0
        audio_filters.append("highpass=f=80")
        audio_filters.append(f"afftdn=nf={denoise_nf}:nr=9")

    # 2. 音量按需纯线性提亮（原声够大不动它，偏小才纯线性放大 + 全版本兼容线性防削波）
    measured_lufs = audio_stats["integrated_lufs"]
    max_db = audio_stats["max_db"]
    applied_gain_db = 0.0
    if not args.no_auto_gain and measured_lufs is not None and measured_lufs < args.quiet_threshold_lufs:
        applied_gain_db = round(min(args.max_gain_db, max(0.0, args.target_lufs - measured_lufs)), 1)
        if applied_gain_db >= 1.0:
            audio_filters.append(f"volume={applied_gain_db}dB")
            if max_db is None or (max_db + applied_gain_db) > -1.5:
                audio_filters.append(f"alimiter=limit={ALIMITER_LIMIT_LINEAR}:attack=5:release=50")

    ext = ".mp4" if has_video else ".m4a"
    if args.output:
        output_path = Path(args.output).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
    elif args.audio_only:
        output_path = output_dir / ".auto-cut-work" / "rough_cut_draft.mp3"
        output_path.parent.mkdir(parents=True, exist_ok=True)
    elif args.overwrite:
        output_path = output_dir / f"{args.base_name}{ext}"
    else:
        output_path = next_version_path(output_dir, base_name=args.base_name, ext=ext)

    use_fps_mode = supports_fps_mode()
    selected_codec = detect_best_video_codec(args.video_codec) if has_video else "none"
    used_batched = len(segments) > args.batch_threshold
    if used_batched:
        used_codec = render_batched(
            input_path=input_path,
            output_path=output_path,
            segments=segments,
            has_video=has_video,
            fade=args.fade,
            audio_filters=audio_filters,
            args=args,
            video_codec=selected_codec,
            use_fps_mode=use_fps_mode,
            target_fps=target_fps,
            audio_start_offset=audio_start_offset,
        )
    else:
        used_codec = render_single_pass(
            input_path=input_path,
            output_path=output_path,
            segments=segments,
            has_video=has_video,
            fade=args.fade,
            audio_filters=audio_filters,
            args=args,
            video_codec=selected_codec,
            use_fps_mode=use_fps_mode,
            target_fps=target_fps,
            audio_start_offset=audio_start_offset,
        )

    kept_duration = sum(e - s for s, e in segments)
    summary: Dict[str, Any] = {
        "output_file": str(output_path),
        "video_codec_used": used_codec,
        "segments_count": len(segments),
        "batched_concat": used_batched,
        "source_fps": media_info["fps"],
        "output_fps": target_fps,
        "audio_start_offset_sec": audio_start_offset,
        "original_duration_sec": round(total_duration, 2),
        "kept_duration_sec": round(kept_duration, 2),
        "removed_duration_sec": round(max(0.0, total_duration - kept_duration), 2),
        "pad_start_sec": pad_start,
        "pad_end_sec": pad_end,
        "snap_to_valley_applied": snap_applied,
        "snapped_boundaries_count": snapped_boundaries,
        "final_segments": [{"start": s, "end": e} for s, e in segments],
        "audio_analysis": audio_stats,
        "applied_linear_gain_db": applied_gain_db,
        "denoise_applied": apply_denoise,
        "denoise_nf_db": denoise_nf,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
