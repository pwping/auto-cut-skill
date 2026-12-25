#!/usr/bin/env python3
"""
阶段 1：口播精剪脚本（智能按需音频处理：克制、自然、绝不过度优化导致刺耳）
功能：
1. 读取保留时间段 JSON（keep_segments.json）
2. 非对称呼吸感留白：句首默认 50ms（避开开口前吸气），句尾默认 120ms（保留尾音自然衰减）
3. 每个剪辑点施加 20ms 音频淡入淡出，消除切口“啪嗒”爆音
4. 智能按需音量提亮：先测原片响度，仅在声音偏小（< -19 LUFS）时纯线性温和提亮至 -17 LUFS（+ 透明防削波限幅），声音原本够大则不放大
5. 智能按需环境降噪（--denoise auto|on|off）：仅在检测到明显环境底噪或手动指定时才温和降噪，干净录音绝不强加频域降噪以免刺耳
6. 锁定 48kHz 标准采样率；自动按版本号递增命名（精剪口播-video.mp4 -> -1.mp4 -> -2.mp4），绝不覆盖旧文件
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def probe_media(input_path: Path) -> Tuple[float, bool]:
    """返回 (总时长秒, 是否包含视频流)。"""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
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
    has_video = any(s.get("codec_type") == "video" for s in info.get("streams", []))
    return duration, has_video


def analyze_audio(input_path: Path) -> Dict[str, Optional[float]]:
    """
    分析原片综合响度 (LUFS)、峰值 (dB) 以及静音/停顿段底噪估算 (dB)。
    用于决定是否需要纯线性提亮或温和环境降噪。
    """
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(input_path),
        "-af",
        "volumedetect,ebur128,silencedetect=n=-35dB:d=0.35",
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

    # 抽样最长的一段停顿估算环境底噪电平
    starts = [float(x) for x in re.findall(r"silence_start:\s*(\d+(?:\.\d+)?)", stderr)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(\d+(?:\.\d+)?)", stderr)]
    noise_floor_db: Optional[float] = None
    best_span: Optional[Tuple[float, float]] = None
    for s, e in zip(starts, ends):
        if e - s >= 0.35 and (best_span is None or (e - s) > (best_span[1] - best_span[0])):
            best_span = (s, e)

    if best_span is not None:
        s, e = best_span
        # 避开首尾 50ms 语音残响
        s_in = s + 0.05
        e_in = min(e - 0.05, s_in + 1.5)
        if e_in - s_in >= 0.2:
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


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="口播视频精剪脚本（非对称留白、防爆音、智能按需纯线性提亮与环境降噪、版本递增）"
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
    parser.add_argument("--no-auto-gain", action="store_true", help="关闭声音偏小自动纯线性提亮")
    parser.add_argument(
        "--denoise",
        default="auto",
        choices=["auto", "on", "off"],
        help="环境底噪清理模式：auto=仅在检测到明显环境底噪(>=-48dB)时温和降噪，on=强制温和降噪，off=关闭",
    )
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
    total_duration, has_video = probe_media(input_path)
    segments = normalize_segments(raw_segments, total_duration, pad_start=pad_start, pad_end=pad_end)
    audio_stats = analyze_audio(input_path)

    audio_filters: List[str] = []

    # 1. 环境音按需温和清理（干净录音绝不强加频域降噪，避免金属毛刺）
    noise_floor = audio_stats["noise_floor_db"]
    apply_denoise = (
        args.denoise == "on"
        or (args.denoise == "auto" and noise_floor is not None and noise_floor >= -48.0)
    )
    if apply_denoise:
        audio_filters.append("highpass=f=80")
        audio_filters.append("afftdn=nf=-25")

    # 2. 音量按需纯线性提亮（原声够大不动它，偏小才纯线性放大 + 透明防削波）
    measured_lufs = audio_stats["integrated_lufs"]
    max_db = audio_stats["max_db"]
    applied_gain_db = 0.0
    if not args.no_auto_gain and measured_lufs is not None and measured_lufs < args.quiet_threshold_lufs:
        applied_gain_db = round(min(14.0, max(0.0, args.target_lufs - measured_lufs)), 1)
        if applied_gain_db >= 1.0:
            audio_filters.append(f"volume={applied_gain_db}dB")
            if max_db is None or (max_db + applied_gain_db) > -1.5:
                audio_filters.append("alimiter=limit=-1.5dB:attack=5:release=50")

    ext = ".mp4" if has_video else ".m4a"
    output_path = next_version_path(output_dir, base_name=args.base_name, ext=ext)

    filter_graph = build_filter_complex(
        segments=segments,
        has_video=has_video,
        fade=args.fade,
        audio_filters=audio_filters,
    )

    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
        tf.write(filter_graph)
        filter_script_path = tf.name

    try:
        cmd = ["ffmpeg", "-y", "-i", str(input_path), "-filter_complex_script", filter_script_path]
        if has_video:
            cmd += [
                "-map", "[vcat]",
                "-map", "[aout]",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-ar", "48000",
                "-c:a", "aac",
                "-b:a", "192k",
                "-movflags", "+faststart",
            ]
        else:
            cmd += ["-map", "[aout]", "-ar", "48000", "-c:a", "aac", "-b:a", "192k"]
        cmd.append(str(output_path))

        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(filter_script_path):
            os.remove(filter_script_path)

    kept_duration = sum(e - s for s, e in segments)
    summary: Dict[str, Any] = {
        "output_file": str(output_path),
        "segments_count": len(segments),
        "original_duration_sec": round(total_duration, 2),
        "kept_duration_sec": round(kept_duration, 2),
        "removed_duration_sec": round(max(0.0, total_duration - kept_duration), 2),
        "pad_start_sec": pad_start,
        "pad_end_sec": pad_end,
        "audio_analysis": audio_stats,
        "applied_linear_gain_db": applied_gain_db,
        "denoise_applied": apply_denoise,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
