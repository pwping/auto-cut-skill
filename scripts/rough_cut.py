#!/usr/bin/env python3
"""
阶段 1：口播精剪脚本
功能：
1. 读取保留时间段 JSON（keep_segments.json）
2. 自动加入 100-200ms（默认 120ms）呼吸感留白，并合并重叠区间
3. 每个剪辑点施加 15-30ms（默认 20ms）音频淡入淡出，消除切口爆音
4. 统一做基础低切降噪与 -14 LUFS 响度标准化
5. 自动按版本号递增命名：精剪口播-video.mp4 -> 精剪口播-video-1.mp4 -> -2.mp4，绝不覆盖旧文件
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple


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
    padding: float,
    min_gap: float = 0.05,
) -> List[Tuple[float, float]]:
    """应用呼吸感留白、边界钳制，并合并重叠或极近区间。"""
    expanded: List[Tuple[float, float]] = []
    for seg in raw_segments:
        s = max(0.0, float(seg["start"]) - padding)
        e = min(total_duration, float(seg["end"]) + padding)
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
    denoise: bool,
    loudnorm: bool,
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

    audio_filters: List[str] = []
    if denoise:
        audio_filters.append("highpass=f=80")
        audio_filters.append("afftdn=nf=-25")
    if loudnorm:
        audio_filters.append("loudnorm=I=-14:TP=-1.5:LRA=11")

    if audio_filters:
        lines.append(f"[acat]{','.join(audio_filters)}[aout]")
    else:
        lines.append("[acat]anull[aout]")

    return "\n".join(lines)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="口播视频精剪脚本（带呼吸感留白、防爆音与自动版本递增）")
    parser.add_argument("--input", required=True, help="原始口播视频路径")
    parser.add_argument("--segments", required=True, help="保留区间 JSON 文件路径")
    parser.add_argument("--output-dir", default=".", help="输出目录（默认当前工作目录）")
    parser.add_argument("--base-name", default="精剪口播-video", help="输出基础文件名")
    parser.add_argument("--padding", type=float, default=0.12, help="前后呼吸感留白秒数（建议 0.10-0.20）")
    parser.add_argument("--fade", type=float, default=0.02, help="切点防爆音淡入淡出秒数（建议 0.015-0.03）")
    parser.add_argument("--no-denoise", action="store_true", help="关闭基础降噪")
    parser.add_argument("--no-loudnorm", action="store_true", help="关闭 -14 LUFS 响度统一")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    segments_path = Path(args.segments).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.exists():
        raise FileNotFoundError(f"找不到输入视频：{input_path}")
    if not segments_path.exists():
        raise FileNotFoundError(f"找不到保留区间文件：{segments_path}")

    raw_segments = json.loads(segments_path.read_text(encoding="utf-8"))
    total_duration, has_video = probe_media(input_path)
    segments = normalize_segments(raw_segments, total_duration, padding=args.padding)

    ext = ".mp4" if has_video else ".m4a"
    output_path = next_version_path(output_dir, base_name=args.base_name, ext=ext)

    filter_graph = build_filter_complex(
        segments=segments,
        has_video=has_video,
        fade=args.fade,
        denoise=not args.no_denoise,
        loudnorm=not args.no_loudnorm,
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
                "-c:a", "aac",
                "-b:a", "192k",
                "-movflags", "+faststart",
            ]
        else:
            cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
        cmd.append(str(output_path))

        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(filter_script_path):
            os.remove(filter_script_path)

    kept_duration = sum(e - s for s, e in segments)
    summary = {
        "output_file": str(output_path),
        "segments_count": len(segments),
        "original_duration_sec": round(total_duration, 2),
        "kept_duration_sec": round(kept_duration, 2),
        "removed_duration_sec": round(max(0.0, total_duration - kept_duration), 2),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
