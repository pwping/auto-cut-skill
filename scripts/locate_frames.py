#!/usr/bin/env python3
"""
阶段 3 辅助工具：百分比坐标网格抽帧脚本
功能：
对视频指定时间点（或单张图片）抽取预览图，并在画面上叠加 10% 步进的百分比标尺网格（0-100%），
供 Agent 用 read_file 精准读出目标按钮/菜单/文字的 {x, y, w, h} 百分比坐标。
支持横屏、竖屏与长截图自适应缩放、按视频时长均匀采样及跨平台字体探测。
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple


def find_fontfile() -> Optional[str]:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    ]
    for p in candidates:
        if p.exists():
            return str(p).replace("\\", "/").replace(":", "\\:")

    # Linux/macOS fontconfig 动态兜底
    if shutil.which("fc-match"):
        try:
            out = subprocess.check_output(
                ["fc-match", "-f", "%{file}", "sans-serif"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=5,
            ).strip()
            if out and Path(out).exists():
                return out.replace("\\", "/").replace(":", "\\:")
        except Exception:
            pass
    return None


def probe_media_info(src: Path) -> Tuple[Optional[float], int, int]:
    """返回 (duration_sec, width, height)。图片时 duration 可能为 None。"""
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "format=duration:stream=width,height",
                "-of",
                "json",
                str(src),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
        info = json.loads(proc.stdout)
        dur_raw = info.get("format", {}).get("duration")
        duration = float(dur_raw) if dur_raw not in (None, "N/A", "") else None
        streams = info.get("streams", [])
        w = int(streams[0].get("width", 1280)) if streams else 1280
        h = int(streams[0].get("height", 720)) if streams else 720
        return duration, w, h
    except Exception:
        return None, 1280, 720


def compute_scale_and_fontsize(src_w: int, src_h: int, max_side: int) -> Tuple[str, int]:
    """按长边不超过 max_side 等比缩放，并根据目标短边自适应计算标尺字号。"""
    if src_w <= 0 or src_h <= 0:
        return f"scale='min({max_side},iw)':-2", 18
    if src_w >= src_h:
        scale_expr = f"scale='min({max_side},iw)':-2"
        out_w = min(max_side, src_w)
        out_h = int(src_h * (out_w / src_w))
    else:
        scale_expr = f"scale=-2:'min({max_side},ih)'"
        out_h = min(max_side, src_h)
        out_w = int(src_w * (out_h / src_h))
    short_side = max(320, min(out_w, out_h))
    fontsize = max(14, min(26, int(round(short_side * 0.025))))
    return scale_expr, fontsize


def draw_grid_ffmpeg(
    src: Path,
    dst: Path,
    src_w: int,
    src_h: int,
    max_side: int = 1280,
    timestamp: Optional[float] = None,
) -> None:
    """用 FFmpeg 绘制 10% 步进网格 + 百分比刻度（跨平台兼容 Win/macOS/Linux）。"""
    scale_expr, fontsize = compute_scale_and_fontsize(src_w, src_h, max_side)
    vf_parts = [
        scale_expr,
        "drawgrid=w=iw/10:h=ih/10:t=2:c=red@0.45",
        "drawgrid=w=iw/2:h=ih/2:t=3:c=blue@0.65",
    ]
    fontfile = find_fontfile()
    if fontfile:
        for pct in range(10, 100, 10):
            frac = pct / 100.0
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=w*{frac:.1f}+4:y=6:fontsize={fontsize}:fontcolor=red:box=1:boxcolor=white@0.85"
            )
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=6:y=h*{frac:.1f}+4:fontsize={fontsize}:fontcolor=blue:box=1:boxcolor=white@0.85"
            )

    vf = ",".join(vf_parts)
    cmd: List[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if timestamp is not None:
        cmd += ["-ss", f"{timestamp:.2f}"]
    cmd += ["-i", str(src), "-vf", vf, "-frames:v", "1", "-update", "1", str(dst)]
    subprocess.run(cmd, check=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="抽取带 0-100% 百分比坐标网格的定位预览图")
    parser.add_argument("--input", required=True, help="录屏视频或截图路径")
    parser.add_argument(
        "--times",
        default="",
        help="视频抽帧时间点（逗号分隔秒数，例如 2,6,12,18；留空则按总时长均匀抽样；输入是图片时忽略）",
    )
    parser.add_argument("--samples", type=int, default=5, help="未指定 --times 时的默认均匀抽帧数（默认 5）")
    parser.add_argument("--max-side", type=int, default=1280, help="输出定位图最大边长像素（默认 1280）")
    parser.add_argument("--out-dir", default=".locate-grid", help="输出目录（默认 .locate-grid）")
    args = parser.parse_args()

    src = Path(args.input).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not src.exists():
        raise FileNotFoundError(f"找不到输入文件：{src}")

    duration, src_w, src_h = probe_media_info(src)
    is_image = src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    outputs: List[str] = []

    if is_image:
        dst = out_dir / f"{src.stem}_grid.jpg"
        draw_grid_ffmpeg(src, dst, src_w=src_w, src_h=src_h, max_side=args.max_side, timestamp=None)
        outputs.append(str(dst))
    else:
        if args.times.strip():
            times = [float(t.strip()) for t in args.times.split(",") if t.strip()]
        elif duration and duration > 0.5:
            count = max(1, args.samples)
            # 按总时长 10% ~ 90% 均匀采样，避开首尾黑帧
            if count == 1:
                times = [round(duration * 0.5, 2)]
            else:
                times = [
                    round(duration * (0.1 + 0.8 * i / (count - 1)), 2)
                    for i in range(count)
                ]
        else:
            times = [0.5]

        for t in times:
            if duration and t >= duration:
                t = max(0.0, duration - 0.1)
            dst = out_dir / f"{src.stem}_t{t:05.1f}s_grid.jpg"
            try:
                draw_grid_ffmpeg(src, dst, src_w=src_w, src_h=src_h, max_side=args.max_side, timestamp=t)
                if dst.exists():
                    outputs.append(str(dst))
            except subprocess.CalledProcessError:
                pass

    print(
        json.dumps(
            {
                "input": str(src),
                "source_size": [src_w, src_h],
                "duration_sec": round(duration, 2) if duration else None,
                "grid_images": outputs,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
