#!/usr/bin/env python3
"""
阶段 1：口播精剪脚本（智能按需音频处理：克制、自然、绝不过度优化导致刺耳）
功能：
1. 读取保留时间段 JSON（keep_segments.json）
2. 非对称呼吸感留白：句首默认 50ms（避开开口前吸气），句尾默认 120ms（保留尾音自然衰减）
3. 每个剪辑点施加 20ms 音频淡入淡出，消除切口“啪嗒”爆音
4. 智能按需音量提亮：先测原片响度，仅在声音偏小（< -19 LUFS）时纯线性温和提亮至 -17 LUFS（+ 透明防削波限幅），声音原本够大则不放大
5. 智能按需环境降噪（--denoise auto|on|off）：按实测底噪自适应温和参数，干净录音绝不强加频域降噪以免刺耳
6. 兼容 VFR 手机录屏防音画漂移、长视频分段防 OOM、全版本 FFmpeg 兼容（-filter_complex_script）
7. 锁定 48kHz 标准采样率；自动按版本号递增命名（精剪口播-video.mp4 -> -1.mp4 -> -2.mp4），绝不覆盖旧文件
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def probe_media(input_path: Path) -> Dict[str, Any]:
    """返回媒体基础信息：总时长、是否含视频流、源视频平均帧率。"""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,avg_frame_rate,r_frame_rate",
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
    video_stream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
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
    return {"duration": duration, "has_video": has_video, "fps": fps}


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


def analyze_audio(input_path: Path, silence_threshold_db: float = -35.0) -> Dict[str, Optional[float]]:
    """
    分析原片综合响度 (LUFS)、峰值 (dB) 以及静音/停顿段底噪估算 (dB)。
    若未找到 >=0.35s 静音段，自动以 0.2s 短停顿兜底抽样一次。
    """
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(input_path),
        "-af",
        f"volumedetect,ebur128,silencedetect=n={silence_threshold_db}dB:d=0.35",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stderr = proc.stderr

    lufs_matches = re.findall(r"^\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr, flags=re.M)
    max_matches = re.findall(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)
    mean_matches = re.findall(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", stderr)

    integrated_lufs = float(lufs_matches[-1]) if lufs_matches else None
    max_db = float(max_matches[-1]) if max_matches else None
    mean_db = float(mean_matches[-1]) if mean_matches else None

    def find_best_silence(log_text: str, min_dur: float) -> Optional[Tuple[float, float]]:
        starts = [float(x) for x in re.findall(r"silence_start:\s*(\d+(?:\.\d+)?)", log_text)]
        ends = [float(x) for x in re.findall(r"silence_end:\s*(\d+(?:\.\d+)?)", log_text)]
        best: Optional[Tuple[float, float]] = None
        for s, e in zip(starts, ends):
            if e - s >= min_dur and (best is None or (e - s) > (best[1] - best[0])):
                best = (s, e)
        return best

    best_span = find_best_silence(stderr, 0.35)
    if best_span is None:
        # 语速极快时尝试 0.2s 短停顿兜底采样底噪
        p_short = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-i",
                str(input_path),
                "-af",
                f"silencedetect=n={silence_threshold_db}dB:d=0.20",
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
        best_span = find_best_silence(p_short.stderr, 0.20)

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


def normalize_segments(
    raw_segments: List[Dict[str, float]],
    total_duration: float,
    pad_start: float,
    pad_end: float,
    min_gap: float = 0.05,
) -> List[Tuple[float, float]]:
    """应用非对称呼吸感留白、边界钳制，并合并重叠或极近区间。"""
    expanded: List[Tuple[float, float]] = []
    for seg in raw_segments:
        s = max(0.0, float(seg["start"]) - pad_start)
        e = min(total_duration, float(seg["end"]) + pad_end)
        if e - s > 0.05:
            expanded.append((s, e))

    if not expanded:
        raise ValueError("保留区间列表为空或全部无效，无法剪辑。")

    expanded.sort(key=lambda x: x[0])
    merged: List[Tuple[float, float]] = [expanded[0]]
    for s, e in expanded[1:]:
        prev_s, prev_e = merged[-1]
        if s <= prev_e + min_gap:
            merged[-1] = (prev_s, max(prev_e, e))
        else:
            merged.append((s, e))
    return merged


def build_filter_complex(
    segments: List[Tuple[float, float]],
    has_video: bool,
    fade: float,
    audio_filters: List[str],
) -> str:
    lines: List[str] = []
    concat_inputs: List[str] = []

    for idx, (start, end) in enumerate(segments):
        dur = max(0.05, end - start)
        safe_fade = min(fade, dur / 4.0)
        fade_out_start = max(0.0, dur - safe_fade)

        if has_video:
            lines.append(
                f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{idx}];"
            )
            concat_inputs.append(f"[v{idx}]")

        lines.append(
            f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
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
    args: argparse.Namespace,
    use_fps_mode: bool,
    target_fps: Optional[float],
) -> List[str]:
    enc: List[str] = [
        "-c:v",
        args.video_codec,
        "-pix_fmt",
        "yuv420p",
    ]
    if args.video_codec in ("libx264", "libx265"):
        enc += ["-preset", args.preset, "-crf", str(args.crf)]
    elif args.preset:
        enc += ["-preset", args.preset]

    # 强制 CFR 消除手机 VFR 录屏拼接后的音画漂移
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
    use_fps_mode: bool,
    target_fps: Optional[float],
) -> None:
    filter_graph = build_filter_complex(
        segments=segments,
        has_video=has_video,
        fade=fade,
        audio_filters=audio_filters,
    )
    compact_graph = filter_graph.replace("\n", "")
    filter_script_path: Optional[str] = None
    if len(compact_graph) > 4000:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write(filter_graph)
            filter_script_path = tf.name

    try:
        cmd = ["ffmpeg", "-y", "-hide_banner", "-i", str(input_path)]
        if filter_script_path:
            # 统一使用所有 FFmpeg 版本兼容的 -filter_complex_script
            cmd += ["-filter_complex_script", filter_script_path]
        else:
            cmd += ["-filter_complex", compact_graph]
        if has_video:
            cmd += ["-map", "[vcat]", "-map", "[aout]"]
            cmd += build_video_encode_args(args, use_fps_mode, target_fps)
        else:
            cmd += ["-map", "[aout]"]
        cmd += ["-ar", "48000", "-c:a", "aac", "-b:a", args.audio_bitrate, str(output_path)]
        subprocess.run(cmd, check=True)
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
    use_fps_mode: bool,
    target_fps: Optional[float],
    batch_size: int = 25,
) -> None:
    """分段较多时分批剪辑再通过 concat demuxer 拼接，避免巨型 filtergraph 造成 OOM。"""
    tmp_dir = Path(tempfile.mkdtemp(prefix="autocut_batch_"))
    try:
        part_files: List[Path] = []
        ext = ".mp4" if has_video else ".m4a"
        for b_idx in range(0, len(segments), batch_size):
            chunk = segments[b_idx : b_idx + batch_size]
            part_path = tmp_dir / f"part_{b_idx // batch_size:03d}{ext}"
            render_single_pass(
                input_path=input_path,
                output_path=part_path,
                segments=chunk,
                has_video=has_video,
                fade=fade,
                audio_filters=[],  # 音频后处理留到最终合并一步统一施加
                args=args,
                use_fps_mode=use_fps_mode,
                target_fps=target_fps,
            )
            part_files.append(part_path)

        concat_list = tmp_dir / "concat.txt"
        concat_lines = [f"file '{p.as_posix()}'" for p in part_files]
        concat_list.write_text("\n".join(concat_lines), encoding="utf-8")

        cmd = ["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(concat_list)]
        if has_video:
            cmd += ["-c:v", "copy", "-movflags", "+faststart"]
        if audio_filters:
            cmd += ["-af", ",".join(audio_filters), "-ar", "48000", "-c:a", "aac", "-b:a", args.audio_bitrate]
        else:
            cmd += ["-c:a", "copy"]
        cmd.append(str(output_path))
        subprocess.run(cmd, check=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="口播视频精剪脚本（非对称留白、防爆音、智能按需纯线性提亮与自适应温和降噪、版本递增）"
    )
    parser.add_argument("--input", required=True, help="原始口播视频路径")
    parser.add_argument("--segments", required=True, help="保留区间 JSON 文件路径")
    parser.add_argument("--output-dir", default=".", help="输出目录（默认当前工作目录）")
    parser.add_argument("--base-name", default="精剪口播-video", help="输出基础文件名")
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
        help="低于该响度才触发纯线性音量提亮（默认 -19.0 LUFS；高于此值则不放大）",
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
    parser.add_argument("--video-codec", default="libx264", help="视频编码器（默认 libx264，可传 h264_nvenc 等）")
    parser.add_argument("--preset", default="medium", help="视频编码预设（默认 medium）")
    parser.add_argument("--crf", type=int, default=18, help="画质 CRF 值（默认 18，仅 x264/x265 生效）")
    parser.add_argument("--audio-bitrate", default="192k", help="音频码率（默认 192k）")
    parser.add_argument("--fps", type=float, default=None, help="可选：锁定输出帧率（默认沿用原片帧率并转 CFR 防漂移）")
    parser.add_argument("--batch-threshold", type=int, default=35, help="分段数超过该值时启用分批拼接防 OOM（默认 35）")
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
    has_video = bool(media_info["has_video"])
    target_fps = args.fps if args.fps is not None else media_info["fps"]

    segments = normalize_segments(raw_segments, total_duration, pad_start=pad_start, pad_end=pad_end)
    audio_stats = analyze_audio(input_path, silence_threshold_db=args.silence_threshold_db)

    audio_filters: List[str] = []

    # 1. 环境音按需自适应温和清理（按实测底噪设定 nf，严禁写死 -25 导致人声金属毛刺）
    noise_floor = audio_stats["noise_floor_db"]
    apply_denoise = args.denoise == "on" or (
        args.denoise == "auto" and noise_floor is not None and noise_floor >= args.denoise_threshold_db
    )
    denoise_nf: Optional[float] = None
    if apply_denoise:
        # 以实测底噪为基础做保守估计，并限制 nr=9dB 防止损伤人声高频
        if noise_floor is not None:
            denoise_nf = round(max(-55.0, min(-30.0, noise_floor + 2.0)), 1)
        else:
            denoise_nf = -38.0
        audio_filters.append("highpass=f=80")
        audio_filters.append(f"afftdn=nf={denoise_nf}:nr=9")

    # 2. 音量按需纯线性提亮（原声够大不动它，偏小才纯线性放大 + 透明防削波）
    measured_lufs = audio_stats["integrated_lufs"]
    max_db = audio_stats["max_db"]
    applied_gain_db = 0.0
    if not args.no_auto_gain and measured_lufs is not None and measured_lufs < args.quiet_threshold_lufs:
        applied_gain_db = round(min(args.max_gain_db, max(0.0, args.target_lufs - measured_lufs)), 1)
        if applied_gain_db >= 1.0:
            audio_filters.append(f"volume={applied_gain_db}dB")
            if max_db is None or (max_db + applied_gain_db) > -1.5:
                audio_filters.append("alimiter=limit=-1.5dB:attack=5:release=50")

    ext = ".mp4" if has_video else ".m4a"
    output_path = next_version_path(output_dir, base_name=args.base_name, ext=ext)
    use_fps_mode = supports_fps_mode()

    used_batched = len(segments) > args.batch_threshold
    if used_batched:
        render_batched(
            input_path=input_path,
            output_path=output_path,
            segments=segments,
            has_video=has_video,
            fade=args.fade,
            audio_filters=audio_filters,
            args=args,
            use_fps_mode=use_fps_mode,
            target_fps=target_fps,
        )
    else:
        render_single_pass(
            input_path=input_path,
            output_path=output_path,
            segments=segments,
            has_video=has_video,
            fade=args.fade,
            audio_filters=audio_filters,
            args=args,
            use_fps_mode=use_fps_mode,
            target_fps=target_fps,
        )

    kept_duration = sum(e - s for s, e in segments)
    summary: Dict[str, Any] = {
        "output_file": str(output_path),
        "segments_count": len(segments),
        "batched_concat": used_batched,
        "source_fps": media_info["fps"],
        "output_fps": target_fps,
        "original_duration_sec": round(total_duration, 2),
        "kept_duration_sec": round(kept_duration, 2),
        "removed_duration_sec": round(max(0.0, total_duration - kept_duration), 2),
        "pad_start_sec": pad_start,
        "pad_end_sec": pad_end,
        "audio_analysis": audio_stats,
        "applied_linear_gain_db": applied_gain_db,
        "denoise_applied": apply_denoise,
        "denoise_nf_db": denoise_nf,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
