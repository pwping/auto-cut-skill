#!/usr/bin/env python3
"""
阶段 3 辅助工具：百分比坐标网格抽帧脚本
功能：
对视频指定时间点（或单张图片）抽取预览图，并在画面上叠加 10% 步进的百分比标尺网格（0-100%），
供 Agent 用 read_file 精准读出目标按钮/菜单/文字的 {x, y, w, h} 百分比坐标，杜绝“怕标歪干脆不标”。
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import List


def find_fontfile() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in candidates:
        if p.exists():
            # FFmpeg drawtext 在 Windows 路径需要转义冒号
            return str(p).replace("\\", "/").replace(":", "\\:")
    return None


def draw_grid_ffmpeg(src: Path, dst: Path, timestamp: float | None = None) -> None:
    """仅用 FFmpeg 绘制 10% 步进网格 + 百分比刻度（跨平台兼容 Win/macOS/Linux）。"""
    vf_parts = [
        "scale=1280:-2",
        "drawgrid=w=iw/10:h=ih/10:t=2:c=red@0.45",
        "drawgrid=w=iw/2:h=ih/2:t=3:c=blue@0.65",
    ]
    fontfile = find_fontfile()
    if fontfile:
        for pct in range(10, 100, 10):
            frac = pct / 100.0
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=w*{frac:.1f}+4:y=6:fontsize=18:fontcolor=red:box=1:boxcolor=white@0.85"
            )
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=6:y=h*{frac:.1f}+4:fontsize=18:fontcolor=blue:box=1:boxcolor=white@0.85"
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
        help="视频抽帧时间点（逗号分隔秒数，例如 2,6,12,18；若输入是图片则忽略）",
    )
    parser.add_argument("--out-dir", default=".locate-grid", help="输出目录（默认 .locate-grid）")
    args = parser.parse_args()

    src = Path(args.input).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not src.exists():
        raise FileNotFoundError(f"找不到输入文件：{src}")

    is_image = src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    outputs: List[str] = []

    if is_image:
        dst = out_dir / f"{src.stem}_grid.jpg"
        draw_grid_ffmpeg(src, dst, timestamp=None)
        outputs.append(str(dst))
    else:
        if not args.times.strip():
            # 默认按 2s, 6s, 10s, 15s, 20s 抽帧
            times = [2.0, 6.0, 10.0, 15.0, 20.0]
        else:
            times = [float(t.strip()) for t in args.times.split(",") if t.strip()]
        for t in times:
            dst = out_dir / f"{src.stem}_t{t:05.1f}s_grid.jpg"
            try:
                draw_grid_ffmpeg(src, dst, timestamp=t)
                if dst.exists():
                    outputs.append(str(dst))
            except subprocess.CalledProcessError:
                pass

    print(json.dumps({"input": str(src), "grid_images": outputs}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
