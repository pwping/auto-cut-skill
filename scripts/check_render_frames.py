#!/usr/bin/env python3
"""
阶段 3 / 4 渲染后自动抽帧质检脚本
功能：
读取 storyboard.json 与已渲染视频（20 秒样片或完整成片），
自动计算每个核心分镜的典型帧（全部 clicks 精确触发帧 + 全部 highlight 标注中点 + 场景代表帧），
按视频实际时长自动过滤越界时间点，一键批量抽帧输出 JPG、可选多宫格验收拼图与结构化 JSON，
供 Agent 使用 read_file 逐帧亲眼验收构图、字幕防撞车、PiP 防遮挡与定位精准度（零偏移）。
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageFont

    HAS_PIL = True
except Exception:
    HAS_PIL = False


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
    only_targets: bool = False,
    click_offset_sec: float = 0.06,
) -> List[Tuple[str, float]]:
    """
    从 storyboard.json 提取待检采样点：(标签, 秒数)。
    - 所有 clicks：抽取精确触发后 click_offset_sec（默认 +0.06s，动效落点最清晰瞬间），确保每个模拟点击都被肉眼核验；
    - 所有 highlights：抽取每个 highlight 的中点；
    - 无定位目标的场景：当 only_targets=False 时抽取场景 45% 处代表帧。
    """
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
        clicks = sc.get("clicks", []) or []
        highlights = sc.get("highlights", []) or []

        for c_idx, ck in enumerate(clicks, start=1):
            at_sec = float(ck.get("atSec", s))
            ts = round(min(effective_e, max(0.05, at_sec + click_offset_sec)), 2)
            if max_sec is None or ts < max_sec - 0.05:
                points.append((f"{sid}_click{c_idx}", ts))

        for h_idx, hl in enumerate(highlights, start=1):
            hs = float(hl.get("startSec", s))
            he = float(hl.get("endSec", effective_e))
            mid = round((hs + he) / 2.0, 2)
            if max_sec is None or mid < max_sec - 0.05:
                points.append((f"{sid}_hl{h_idx}", max(0.05, mid)))

        if not clicks and not highlights and not only_targets:
            mid = round(s + (effective_e - s) * 0.45, 2)
            if max_sec is None or mid < max_sec - 0.05:
                points.append((sid, max(0.05, mid)))

    if not points and not only_targets and max_sec and max_sec > 0.5:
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


def build_contact_sheets(
    extracted: List[Dict[str, Any]],
    out_dir: Path,
    prefix: str,
    cols: int = 4,
    chunk_size: int = 12,
) -> List[str]:
    """将抽出的验收帧按每 12 帧拼成多宫格总览图，方便一次 read_file 快速复检全部落点。"""
    if not HAS_PIL or not extracted:
        return []
    sheets: List[str] = []
    for i in range(0, len(extracted), chunk_size):
        chunk = extracted[i : i + chunk_size]
        imgs: List[Tuple["Image.Image", str]] = []
        for item in chunk:
            p = Path(item["image"])
            if not p.exists():
                continue
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                scale = min(360 / rgb.width, 540 / rgb.height, 1.0)
                nw = max(2, int(round(rgb.width * scale)))
                nh = max(2, int(round(rgb.height * scale)))
                imgs.append((rgb.resize((nw, nh), Image.Resampling.LANCZOS), f"{item['label']} ({item['sec']:.2f}s)"))
        if not imgs:
            continue
        cell_w = max(im.width for im, _ in imgs)
        cell_h = max(im.height for im, _ in imgs)
        pad, title_h = 12, 28
        actual_cols = min(cols, len(imgs))
        rows = (len(imgs) + actual_cols - 1) // actual_cols
        canvas = Image.new("RGB", (pad + actual_cols * (cell_w + pad), pad + rows * (cell_h + title_h + pad)), (15, 23, 42))
        draw = ImageDraw.Draw(canvas)
        font = None
        for fp in (
            Path("C:/Windows/Fonts/msyh.ttc"),
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("/System/Library/Fonts/PingFang.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ):
            if fp.exists():
                try:
                    font = ImageFont.truetype(str(fp), size=14)
                    break
                except Exception:
                    pass
        if font is None:
            try:
                font = ImageFont.load_default()
            except Exception:
                font = None
        for idx, (im, title) in enumerate(imgs):
            r, c = idx // actual_cols, idx % actual_cols
            x = pad + c * (cell_w + pad)
            y = pad + r * (cell_h + title_h + pad)
            draw.rectangle([x, y, x + cell_w, y + title_h - 2], fill=(30, 41, 59))
            draw.text((x + 8, y + 7), title[:44], fill=(248, 250, 252), font=font)
            canvas.paste(im, (x + (cell_w - im.width) // 2, y + title_h + (cell_h - im.height) // 2))
        out_sheet = out_dir / f"{prefix}contact_sheet_{i // chunk_size + 1}.jpg"
        canvas.save(out_sheet, quality=90)
        sheets.append(str(out_sheet))
    return sheets


def build_compare_grids(
    video_paths: List[Path],
    times: List[float],
    out_dir: Path,
    cell_width: int = 640,
) -> List[Dict[str, Any]]:
    """把多套候选风格在同一秒的帧拼成 2~3 列彩色网格图 + 去色线框骨架对比图（防换皮雷同）。"""
    n = len(video_paths)
    cols = min(3, n)
    rows = (n + cols - 1) // cols
    gap = 12
    results: List[Dict[str, Any]] = []

    for ts in times:
        color_out = out_dir / f"compare_styles_t{ts:.2f}s.jpg"
        wire_out = out_dir / f"compare_styles_t{ts:.2f}s_wireframe.jpg"

        cell_h = round(cell_width * 9 / 16)
        try:
            wh = subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height",
                    "-of",
                    "csv=p=0:s=x",
                    str(video_paths[0]),
                ],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            if "x" in wh:
                vw, vh = (int(x) for x in wh.split("x")[:2])
                if vw > 0 and vh > 0:
                    cell_h = max(120, int(round(cell_width * vh / vw)) // 2 * 2)
        except Exception:
            pass

        def _render_grid(out_file: Path, wireframe: bool) -> bool:
            cmd: List[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            for vp in video_paths:
                cmd.extend(["-ss", f"{ts:.2f}", "-i", str(vp)])

            filters: List[str] = []
            layout_parts: List[str] = []
            for idx in range(n):
                r = idx // cols
                c = idx % cols
                x_pos = c * (cell_width + gap)
                y_pos = r * (cell_h + gap)
                layout_parts.append(f"{x_pos}_{y_pos}")
                base_vf = (
                    f"[{idx}:v]scale={cell_width}:{cell_h}:force_original_aspect_ratio=decrease,"
                    f"pad={cell_width}:{cell_h}:(ow-iw)/2:(oh-ih)/2:color=0x111827"
                )
                if wireframe:
                    base_vf += ",format=gray,edgedetect=low=0.08:high=0.22:mode=colormix"
                filters.append(f"{base_vf}[v{idx}]")

            inputs_tag = "".join(f"[v{idx}]" for idx in range(n))
            layout_str = "|".join(layout_parts)
            filters.append(
                f"{inputs_tag}xstack=inputs={n}:layout={layout_str}:fill=0x0f172a[grid]"
            )
            cmd.extend(
                [
                    "-filter_complex",
                    ";".join(filters),
                    "-map",
                    "[grid]",
                    "-frames:v",
                    "1",
                    "-update",
                    "1",
                    str(out_file),
                ]
            )
            try:
                subprocess.run(cmd, check=True)
                return out_file.exists()
            except subprocess.CalledProcessError:
                return False

        ok_c = _render_grid(color_out, wireframe=False)
        ok_w = _render_grid(wire_out, wireframe=True)
        if ok_c or ok_w:
            results.append(
                {
                    "sec": round(ts, 2),
                    "color_grid": str(color_out) if ok_c else None,
                    "wireframe_grid": str(wire_out) if ok_w else None,
                    "layout": f"{rows}x{cols} (按从左到右、从上到下依次为 Style 1 ~ Style {n})",
                }
            )
    return results


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="按 storyboard.json 自动批量抽帧用于第 3/4 步画面自检（含全部 clicks 触发帧）与多风格对比"
    )
    parser.add_argument("--video", default="", help="待验收的视频路径（单视频抽帧模式）")
    parser.add_argument(
        "--compare-videos",
        default="",
        help="多套候选风格同秒网格对比模式：逗号分隔多个样片路径",
    )
    parser.add_argument("--compare-times", default="", help="可选：多风格对比采样秒数，逗号分隔")
    parser.add_argument("--storyboard", default=".auto-cut-work/storyboard.json", help="分镜 JSON 路径（默认 .auto-cut-work/storyboard.json）")
    parser.add_argument("--prefix", default="", help="输出图片前缀（例如 s1 / final）")
    parser.add_argument("--out-dir", default=".auto-cut-work/render-check", help="抽帧输出目录（默认 .auto-cut-work/render-check）")
    parser.add_argument("--max-side", type=int, default=1280, help="抽帧图最大边长（默认 1280）")
    parser.add_argument("--max-sec", type=float, default=None, help="可选：限制最大抽帧时间秒数")
    parser.add_argument("--max-frames", type=int, default=0, help="可选：最多均匀保留的代表帧数量（默认 0 不限制）")
    parser.add_argument(
        "--only-targets",
        action="store_true",
        help="仅抽取 clicks 触发帧与 highlights 中点帧，专门核验定位精准度",
    )
    parser.add_argument(
        "--contact-sheet",
        action="store_true",
        help="额外生成多宫格总览拼图，便于一次 read_file 快速复核所有帧",
    )
    args = parser.parse_args()

    sb_path = Path(args.storyboard).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    storyboard: Dict[str, Any] = {}
    if sb_path.exists():
        storyboard = json.loads(sb_path.read_text(encoding="utf-8-sig"))

    # 模式 A：多套风格同秒彩色网格 + 去色线框骨架对比
    if args.compare_videos.strip():
        vpaths = [Path(p.strip()).resolve() for p in args.compare_videos.split(",") if p.strip()]
        missing = [str(p) for p in vpaths if not p.exists()]
        if missing:
            raise FileNotFoundError(f"对比视频不存在：{', '.join(missing)}")
        min_dur = min((probe_video_duration(p) or 15.0) for p in vpaths)
        if args.compare_times.strip():
            times = [float(x.strip()) for x in args.compare_times.split(",") if x.strip()]
        else:
            pts = collect_sample_points(storyboard, max_sec=min_dur)
            if pts:
                picked = pts[:3] if len(pts) <= 3 else [pts[0], pts[len(pts) // 2], pts[-1]]
                times = [t for _, t in picked]
            else:
                times = [round(min_dur * r, 2) for r in (0.18, 0.52, 0.82)]
        times = [max(0.1, min(min_dur - 0.15, t)) for t in times]
        grids = build_compare_grids(vpaths, times, out_dir=out_dir)
        print(
            json.dumps(
                {
                    "mode": "compare-styles",
                    "videos": [str(p) for p in vpaths],
                    "grids_count": len(grids),
                    "grids": grids,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if not args.video.strip():
        raise ValueError("必须传入 --video（单视频抽帧）或 --compare-videos（多风格防换皮对比）。")

    video_path = Path(args.video).resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"找不到待验收视频：{video_path}")

    video_dur = probe_video_duration(video_path)
    effective_max = args.max_sec if args.max_sec is not None else video_dur
    points = collect_sample_points(storyboard, max_sec=effective_max, only_targets=args.only_targets)

    if args.max_frames and args.max_frames > 0 and len(points) > args.max_frames:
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

    sheets = build_contact_sheets(extracted, out_dir, prefix) if args.contact_sheet else []

    print(
        json.dumps(
            {
                "video": str(video_path),
                "video_duration_sec": round(video_dur, 2) if video_dur else None,
                "only_targets": args.only_targets,
                "frames_count": len(extracted),
                "contact_sheets": sheets,
                "frames": extracted,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
