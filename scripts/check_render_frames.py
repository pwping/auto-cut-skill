#!/usr/bin/env python3
"""
阶段 3A / 3B 渲染后自动抽帧质检脚本
功能：
读取 storyboard.json 与已渲染视频（15 秒样片或完整成片），
自动计算每个核心分镜的典型帧（场景中点 + 全部 highlight 标注中点），
按视频实际时长自动过滤越界时间点，一键批量抽帧输出 JPG 与结构化 JSON，
供 Agent 使用 read_file 逐帧亲眼验收构图、字幕防撞车、PiP 防遮挡与标注防裁切。
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def probe_video_duration(video_path: Path) -> Optional[float]:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return float(out)
    except Exception:
        return None


def collect_sample_points(
    storyboard: Dict[str, Any],
    max_sec: Optional[float],
) -> List[Tuple[str, float]]:
    """从 storyboard.json 提取待检采样点：(标签, 秒数)。"""
    points: List[Tuple[str, float]] = []
    scenes = storyboard.get("scenes", []) or []

    for idx, sc in enumerate(scenes, start=1):
        sid = str(sc.get("id") or f"scene-{idx:02d}")
        s = float(sc.get("startSec", 0.0))
        e = float(sc.get("endSec", 0.0))
        if e <= s:
            continue
        if max_sec is not None and s >= max_sec - 0.05:
            continue

        effective_e = min(e, max_sec - 0.1) if max_sec is not None else e
        highlights = sc.get("highlights", []) or []

        if highlights:
            # 有标注的场景：优先抽取每个 highlight 的中点，确保所有标注框都被肉眼核验
            for h_idx, hl in enumerate(highlights, start=1):
                hs = float(hl.get("startSec", s))
                he = float(hl.get("endSec", effective_e))
                mid = round((hs + he) / 2.0, 2)
                if max_sec is None or mid < max_sec - 0.05:
                    points.append((f"{sid}_hl{h_idx}", max(0.05, mid)))
        else:
            # 无标注的场景：抽取场景开场入场完成后的稳定帧（约 45% 处）
            mid = round(s + (effective_e - s) * 0.45, 2)
            if max_sec is None or mid < max_sec - 0.05:
                points.append((sid, max(0.05, mid)))

    # 若 storyboard 场景为空或全超范围，按视频时长均匀保底抽 3 帧
    if not points and max_sec and max_sec > 0.5:
        for i, ratio in enumerate((0.2, 0.5, 0.8), start=1):
            points.append((f"sample_{i}", round(max_sec * ratio, 2)))
    return points


def extract_frame(video_path: Path, timestamp: float, out_file: Path, max_side: int) -> bool:
    scale_expr = (
        f"scale='if(gte(iw,ih),min({max_side},iw),-2)':'if(gte(iw,ih),-2,min({max_side},ih))'"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{timestamp:.2f}",
        "-i",
        str(video_path),
        "-vf",
        scale_expr,
        "-frames:v",
        "1",
        "-update",
        "1",
        str(out_file),
    ]
    try:
        subprocess.run(cmd, check=True)
        return out_file.exists()
    except subprocess.CalledProcessError:
        return False


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="按 storyboard.json 自动批量抽帧用于阶段 3A/3B 画面自检")
    parser.add_argument("--video", required=True, help="待验收的视频路径（样片或最终成片）")
    parser.add_argument("--storyboard", default="storyboard.json", help="分镜 JSON 路径")
    parser.add_argument("--prefix", default="", help="输出图片前缀（例如 s1 / s2 / final）")
    parser.add_argument("--out-dir", default=".render-check", help="抽帧输出目录（默认 .render-check）")
    parser.add_argument("--max-side", type=int, default=1280, help="抽帧图最大边长（默认 1280）")
    parser.add_argument("--max-sec", type=float, default=None, help="可选：限制最大抽帧时间秒数（默认按视频实际时长）")
    parser.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="可选：最多均匀保留的代表帧数量（默认 0 不限制；导出 motion-preset/preview-frames 时建议设为 4 或 5）",
    )
    args = parser.parse_args()

    video_path = Path(args.video).resolve()
    sb_path = Path(args.storyboard).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not video_path.exists():
        raise FileNotFoundError(f"找不到待验收视频：{video_path}")

    storyboard: Dict[str, Any] = {}
    if sb_path.exists():
        storyboard = json.loads(sb_path.read_text(encoding="utf-8"))

    video_dur = probe_video_duration(video_path)
    effective_max = args.max_sec if args.max_sec is not None else video_dur
    points = collect_sample_points(storyboard, max_sec=effective_max)

    if args.max_frames and args.max_frames > 0 and len(points) > args.max_frames:
        # 优先保留首帧、尾帧及中间均匀分布的代表帧（兼顾带标注的帧）
        if args.max_frames == 1:
            points = [points[0]]
        else:
            picked_indices = sorted(
                {round(i * (len(points) - 1) / (args.max_frames - 1)) for i in range(args.max_frames)}
            )
            points = [points[i] for i in picked_indices]

    prefix = f"{args.prefix}_" if args.prefix else f"{video_path.stem}_"
    extracted: List[Dict[str, Any]] = []
    for label, ts in points:
        out_file = out_dir / f"{prefix}{label}_t{ts:.2f}s.jpg"
        if extract_frame(video_path, ts, out_file, max_side=args.max_side):
            extracted.append({"label": label, "sec": ts, "image": str(out_file)})

    print(
        json.dumps(
            {
                "video": str(video_path),
                "video_duration_sec": round(video_dur, 2) if video_dur else None,
                "frames_count": len(extracted),
                "frames": extracted,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
