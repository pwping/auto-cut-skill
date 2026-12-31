#!/usr/bin/env python3
"""
阶段 3 核心定位工具：高精度坐标网格抽帧 + 局部放大精读 + 视频时间轴扫描 + 渲染前坐标回绘核验

功能模式：
1. 精细网格抽帧（默认）：
   对视频指定时间点（或单张图片）抽帧并叠加 5% 细分线 + 10% 主红线 + 50% 蓝中轴线及清晰刻度，
   供 Agent 用 read_file 精准读出目标按钮/输入框/菜单的百分比坐标。
2. 局部区域放大精读（--crop x,y,w,h）：
   把目标所在的局部百分比区域放大裁剪，并叠加原图绝对百分比坐标刻度（2% 步进），
   适用于小按钮、小复选框、密集列表或小字，定位精度可达 ±0.5%。
3. 视频时间轴扫描拼图（--scan-start / --scan-end / --scan-step）：
   在指定时间段内按固定步长（如 0.5s）抽帧并拼成带精确秒数标签的联系表（Contact Sheet），
   一眼确认目标按钮在哪一秒完全出现、哪一秒处于页面转场动画，杜绝“点早/点晚/点在转场白屏上”。
4. 渲染前坐标回绘核验（--verify-storyboard storyboard.json）：
   自动读取 storyboard.json 中的全部 clicks 与 highlights，根据
     mediaSec = videoStartSec + (targetSec - sceneStartSec) * playbackRate
   从原始素材（图片或视频精确 mediaSec 帧）抽帧，在原图坐标上直接画出醒目十字准星 + 目标框 + 标签，
   并生成单张核验图与总览拼图。渲染前只需 read_file 扫一眼即可 100% 抓出任何偏移或时间错位！
"""

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    HAS_PIL = True
except Exception:
    HAS_PIL = False


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def find_font_path() -> Optional[Path]:
    candidates = [
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/msyhbd.ttc"),
        Path("C:/Windows/Fonts/simhei.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return p

    if shutil.which("fc-match"):
        try:
            out = subprocess.check_output(
                ["fc-match", "-f", "%{file}", "sans-serif"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=5,
            ).strip()
            if out and Path(out).exists():
                return Path(out)
        except Exception:
            pass
    return None


def find_ffmpeg_fontfile() -> Optional[str]:
    # FFmpeg drawtext 仅渲染数字，优先拉丁字体避免 ttc 索引问题
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return str(p).replace("\\", "/").replace(":", "\\:")
    fp = find_font_path()
    return str(fp).replace("\\", "/").replace(":", "\\:") if fp else None


def load_pil_font(size: int) -> Any:
    if not HAS_PIL:
        return None
    fp = find_font_path()
    if fp:
        try:
            return ImageFont.truetype(str(fp), size=size)
        except Exception:
            pass
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def probe_media_info(src: Path) -> Tuple[Optional[float], int, int]:
    """返回 (duration_sec, display_width, display_height)。自动处理图片 EXIF 旋转与视频 rotation 旋转元数据。"""
    is_img = src.suffix.lower() in IMAGE_EXTS
    if is_img and HAS_PIL:
        try:
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                return None, im.width, im.height
        except Exception:
            pass
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "format=duration:stream=width,height:stream_tags=rotate:stream_side_data=rotation",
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
        duration = None if is_img else (float(dur_raw) if dur_raw not in (None, "N/A", "") else None)
        streams = info.get("streams", [])
        if streams:
            st = streams[0]
            w = int(st.get("width", 1280))
            h = int(st.get("height", 720))
            rot = 0.0
            tags = st.get("tags") or {}
            if tags.get("rotate") is not None:
                try:
                    rot = float(tags["rotate"])
                except Exception:
                    pass
            for sd in st.get("side_data_list") or []:
                if sd.get("rotation") is not None:
                    try:
                        rot = float(sd["rotation"])
                    except Exception:
                        pass
            if int(round(abs(rot))) % 180 == 90:
                w, h = h, w
            return duration, w, h
        return duration, 1280, 720
    except Exception:
        return None, 1280, 720


def extract_raw_frame(src: Path, dst: Path, timestamp: Optional[float] = None) -> bool:
    """帧级精确抽取原始显示分辨率帧（自动 EXIF 旋正图片；视频采用两段式精确 seek，兼容 VFR 手机录屏）。"""
    if src.suffix.lower() in IMAGE_EXTS and HAS_PIL:
        try:
            with Image.open(src) as im:
                ImageOps.exif_transpose(im).convert("RGB").save(dst, quality=95)
            return dst.exists()
        except Exception:
            pass
    cmd: List[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if timestamp is not None:
        ts = max(0.0, timestamp)
        if ts > 2.0:
            # 两段式精确 seek：先粗跳到目标前 1.5s，再逐帧精解 1.5s，兼顾速度与 VFR 帧级精度
            cmd += ["-ss", f"{ts - 1.5:.3f}", "-i", str(src), "-ss", "1.500"]
        else:
            cmd += ["-i", str(src), "-ss", f"{ts:.3f}"]
    else:
        cmd += ["-i", str(src)]
    cmd += ["-frames:v", "1", "-q:v", "2", "-update", "1", str(dst)]
    try:
        subprocess.run(cmd, check=True)
        return dst.exists()
    except subprocess.CalledProcessError:
        return False


def resize_keep_aspect(img: "Image.Image", max_side: int) -> "Image.Image":
    w, h = img.size
    if max(w, h) <= max_side:
        return img
    scale = max_side / float(max(w, h))
    nw = max(2, int(round(w * scale)))
    nh = max(2, int(round(h * scale)))
    return img.resize((nw, nh), Image.Resampling.LANCZOS)


def draw_fine_grid_pil(
    src_img: "Image.Image",
    dst: Path,
    max_side: int = 1280,
    x_range: Tuple[float, float] = (0.0, 100.0),
    y_range: Tuple[float, float] = (0.0, 100.0),
    header_text: str = "",
) -> None:
    """
    在图像上绘制高精度百分比标尺网格：
    - 全图模式（0-100%）：5% 浅红细分线 + 10% 深红主线 + 50% 蓝中轴线 + 上/下/左/右刻度
    - 局部放大模式（如 span <= 40%）：2% 细分线 + 5% 主线，直接标原图绝对百分比坐标
    """
    img = resize_keep_aspect(src_img.convert("RGB"), max_side)
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    x0, x1 = x_range
    y0, y1 = y_range
    span_x = max(1e-6, x1 - x0)
    span_y = max(1e-6, y1 - y0)
    span_max = max(span_x, span_y)

    if span_max <= 35:
        minor_step, major_step = 2, 10
        label_step = 4 if span_max <= 25 else 5
    else:
        minor_step, major_step = 5, 10
        label_step = 10

    short_side = max(320, min(w, h))
    fontsize = max(13, min(22, int(round(short_side * 0.022))))
    font = load_pil_font(fontsize)

    def x_to_px(pct: float) -> int:
        return int(round((pct - x0) / span_x * w))

    def y_to_px(pct: float) -> int:
        return int(round((pct - y0) / span_y * h))

    # 竖线（X 轴）
    start_x = int(math.ceil(x0 / minor_step) * minor_step)
    end_x = int(math.floor(x1 / minor_step) * minor_step)
    for pct in range(start_x, end_x + 1, minor_step):
        if pct <= x0 + 0.1 or pct >= x1 - 0.1:
            continue
        px = x_to_px(pct)
        if pct == 50:
            draw.line([(px, 0), (px, h)], fill=(37, 99, 235, 190), width=3)
        elif pct % major_step == 0:
            draw.line([(px, 0), (px, h)], fill=(239, 68, 68, 150), width=2)
        else:
            draw.line([(px, 0), (px, h)], fill=(239, 68, 68, 70), width=1)

        if pct % label_step == 0:
            txt = str(pct)
            tb = draw.textbbox((0, 0), txt, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            # 顶部刻度
            bx = min(max(2, px + 3), w - tw - 6)
            by = 4 if not header_text else fontsize + 14
            draw.rectangle([bx - 2, by - 1, bx + tw + 2, by + th + 2], fill=(255, 255, 255, 220))
            draw.text((bx, by), txt, fill=(220, 38, 38, 255), font=font)
            # 底部镜像刻度（方便下半屏元素读数）
            by2 = h - th - 6
            draw.rectangle([bx - 2, by2 - 1, bx + tw + 2, by2 + th + 2], fill=(255, 255, 255, 220))
            draw.text((bx, by2), txt, fill=(220, 38, 38, 255), font=font)

    # 横线（Y 轴）
    start_y = int(math.ceil(y0 / minor_step) * minor_step)
    end_y = int(math.floor(y1 / minor_step) * minor_step)
    for pct in range(start_y, end_y + 1, minor_step):
        if pct <= y0 + 0.1 or pct >= y1 - 0.1:
            continue
        py = y_to_px(pct)
        if pct == 50:
            draw.line([(0, py), (w, py)], fill=(37, 99, 235, 190), width=3)
        elif pct % major_step == 0:
            draw.line([(0, py), (w, py)], fill=(239, 68, 68, 150), width=2)
        else:
            draw.line([(0, py), (w, py)], fill=(239, 68, 68, 70), width=1)

        if pct % label_step == 0:
            txt = str(pct)
            tb = draw.textbbox((0, 0), txt, font=font)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            by = min(max(2, py + 3), h - th - 6)
            # 左侧刻度
            draw.rectangle([4, by - 1, 8 + tw, by + th + 2], fill=(255, 255, 255, 220))
            draw.text((6, by), txt, fill=(29, 78, 216, 255), font=font)
            # 右侧镜像刻度
            rx = w - tw - 8
            draw.rectangle([rx - 2, by - 1, rx + tw + 2, by + th + 2], fill=(255, 255, 255, 220))
            draw.text((rx, by), txt, fill=(29, 78, 216, 255), font=font)

    if header_text:
        h_font = load_pil_font(max(13, fontsize - 1))
        tb = draw.textbbox((0, 0), header_text, font=h_font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        draw.rectangle([0, 0, min(w, tw + 20), th + 10], fill=(15, 23, 42, 220))
        draw.text((10, 4), header_text, fill=(255, 255, 255, 255), font=h_font)

    merged = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    merged.save(dst, quality=92)


def draw_grid_ffmpeg_fallback(
    src: Path,
    dst: Path,
    src_w: int,
    src_h: int,
    max_side: int = 1280,
    timestamp: Optional[float] = None,
) -> None:
    """无 Pillow 时的 FFmpeg 降级网格绘制（含 5% 细分线与 10% 主线）。"""
    if src_w >= src_h:
        scale_expr = f"scale='min({max_side},iw)':-2"
        short_side = max(320, int(src_h * min(max_side, src_w) / max(1, src_w)))
    else:
        scale_expr = f"scale=-2:'min({max_side},ih)'"
        short_side = max(320, int(src_w * min(max_side, src_h) / max(1, src_h)))
    fontsize = max(14, min(24, int(round(short_side * 0.024))))
    vf_parts = [
        scale_expr,
        "drawgrid=w=iw/20:h=ih/20:t=1:c=red@0.25",
        "drawgrid=w=iw/10:h=ih/10:t=2:c=red@0.50",
        "drawgrid=w=iw/2:h=ih/2:t=3:c=blue@0.70",
    ]
    fontfile = find_ffmpeg_fontfile()
    if fontfile:
        for pct in range(10, 100, 10):
            frac = pct / 100.0
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=w*{frac:.1f}+4:y=6:fontsize={fontsize}:fontcolor=red:box=1:boxcolor=white@0.85"
            )
            vf_parts.append(
                f"drawtext=fontfile='{fontfile}':expansion=none:text='{pct}':x=6:y=h*{frac:.1f}+4:fontsize={fontsize}:fontcolor=blue:box=1:boxcolor=white@0.85"
            )
    cmd: List[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if timestamp is not None:
        cmd += ["-ss", f"{timestamp:.3f}"]
    cmd += ["-i", str(src), "-vf", ",".join(vf_parts), "-frames:v", "1", "-update", "1", str(dst)]
    subprocess.run(cmd, check=True)


def render_grid_for_source(
    src: Path,
    dst: Path,
    src_w: int,
    src_h: int,
    max_side: int,
    timestamp: Optional[float] = None,
    crop_pct: Optional[Tuple[float, float, float, float]] = None,
) -> bool:
    """统一网格输出入口：优先用 PIL 绘制高精度双层网格与局部放大精读图。"""
    if not HAS_PIL:
        draw_grid_ffmpeg_fallback(src, dst, src_w, src_h, max_side=max_side, timestamp=timestamp)
        return dst.exists()

    with tempfile.TemporaryDirectory() as td:
        raw_path = Path(td) / "raw.jpg"
        if not extract_raw_frame(src, raw_path, timestamp=timestamp):
            return False
        with Image.open(raw_path) as raw_img:
            img = raw_img.convert("RGB")
            iw, ih = img.size
            x_range = (0.0, 100.0)
            y_range = (0.0, 100.0)
            header = f"{src.name} ({iw}x{ih})" + (f" @ {timestamp:.2f}s" if timestamp is not None else "")
            if crop_pct is not None:
                cx, cy, cw, ch = crop_pct
                cx0 = max(0.0, min(98.0, cx))
                cy0 = max(0.0, min(98.0, cy))
                cx1 = max(cx0 + 2.0, min(100.0, cx0 + cw))
                cy1 = max(cy0 + 2.0, min(100.0, cy0 + ch))
                px0 = int(round(iw * cx0 / 100.0))
                py0 = int(round(ih * cy0 / 100.0))
                px1 = max(px0 + 4, int(round(iw * cx1 / 100.0)))
                py1 = max(py0 + 4, int(round(ih * cy1 / 100.0)))
                img = img.crop((px0, py0, px1, py1))
                x_range = (cx0, cx1)
                y_range = (cy0, cy1)
                header += f" | CROP x:[{cx0:.0f}-{cx1:.0f}%] y:[{cy0:.0f}-{cy1:.0f}%]"
            draw_fine_grid_pil(img, dst, max_side=max_side, x_range=x_range, y_range=y_range, header_text=header)
    return dst.exists()


def build_contact_sheet(
    items: List[Tuple[Path, str]],
    out_path: Path,
    cols: int = 4,
    cell_max_w: int = 380,
    cell_max_h: int = 560,
) -> Optional[Path]:
    """把多张定位/扫描图拼成清晰的多宫格联系表，便于一次 read_file 全览。"""
    if not HAS_PIL or not items:
        return None
    loaded: List[Tuple["Image.Image", str]] = []
    for p, title in items:
        if not p.exists():
            continue
        with Image.open(p) as im:
            rgb = im.convert("RGB")
            scale = min(cell_max_w / rgb.width, cell_max_h / rgb.height, 1.0)
            nw = max(2, int(round(rgb.width * scale)))
            nh = max(2, int(round(rgb.height * scale)))
            loaded.append((rgb.resize((nw, nh), Image.Resampling.LANCZOS), title))
    if not loaded:
        return None

    cell_w = max(im.width for im, _ in loaded)
    cell_h = max(im.height for im, _ in loaded)
    pad = 14
    title_h = 30
    actual_cols = min(cols, len(loaded))
    rows = (len(loaded) + actual_cols - 1) // actual_cols
    canvas_w = pad + actual_cols * (cell_w + pad)
    canvas_h = pad + rows * (cell_h + title_h + pad)

    sheet = Image.new("RGB", (canvas_w, canvas_h), (15, 23, 42))
    draw = ImageDraw.Draw(sheet)
    font = load_pil_font(15)

    for idx, (im, title) in enumerate(loaded):
        r = idx // actual_cols
        c = idx % actual_cols
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + title_h + pad)
        # 标题栏
        draw.rectangle([x, y, x + cell_w, y + title_h - 2], fill=(30, 41, 59))
        draw.text((x + 8, y + 6), title[:46], fill=(248, 250, 252), font=font)
        # 图像居中放入单元格
        ox = x + (cell_w - im.width) // 2
        oy = y + title_h + (cell_h - im.height) // 2
        sheet.paste(im, (ox, oy))

    sheet.save(out_path, quality=90)
    return out_path


def run_timeline_scan(
    src: Path,
    out_dir: Path,
    start_sec: float,
    end_sec: float,
    step_sec: float,
    max_side: int,
) -> Dict[str, Any]:
    """按固定步长扫描视频片段，输出带秒数的联系表，用于精准找准操作出现的帧。"""
    duration, src_w, src_h = probe_media_info(src)
    if duration is not None:
        end_sec = min(end_sec, max(0.0, duration - 0.05))
    start_sec = max(0.0, start_sec)
    step_sec = max(0.1, step_sec)
    if end_sec < start_sec:
        end_sec = start_sec

    times: List[float] = []
    t = start_sec
    while t <= end_sec + 1e-6 and len(times) < 40:
        times.append(round(t, 2))
        t += step_sec

    frame_items: List[Tuple[Path, str]] = []
    with tempfile.TemporaryDirectory() as td:
        for ts in times:
            fp = Path(td) / f"scan_{ts:06.2f}.jpg"
            if extract_raw_frame(src, fp, timestamp=ts):
                frame_items.append((fp, f"t = {ts:.2f}s"))
        sheet_path = out_dir / f"{src.stem}_scan_{start_sec:.1f}s_{end_sec:.1f}s.jpg"
        built = build_contact_sheet(frame_items, sheet_path, cols=5, cell_max_w=300, cell_max_h=500)

    return {
        "mode": "timeline-scan",
        "input": str(src),
        "source_size": [src_w, src_h],
        "duration_sec": round(duration, 2) if duration else None,
        "scanned_times": times,
        "contact_sheet": str(built) if built else None,
    }


def draw_target_overlay(
    raw_img: "Image.Image",
    dst: Path,
    point: Optional[Tuple[float, float]],
    box: Optional[Tuple[float, float, float, float]],
    label: str,
    banner: str,
    max_side: int = 1080,
) -> None:
    """在原始素材精准帧上绘制高对比度十字准星、中心点、边界框与诊断横幅。"""
    img = resize_keep_aspect(raw_img.convert("RGB"), max_side)
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # 1. 边界框（若有）
    if box is not None:
        bx, by, bw, bh = box
        x0 = int(round(bx / 100.0 * w))
        y0 = int(round(by / 100.0 * h))
        x1 = int(round((bx + bw) / 100.0 * w))
        y1 = int(round((by + bh) / 100.0 * h))
        draw.rectangle([x0, y0, x1, y1], fill=(239, 68, 68, 45), outline=(239, 68, 68, 255), width=4)

    # 2. 十字准星 + 中心靶心
    if point is not None:
        px = int(round(point[0] / 100.0 * w))
        py = int(round(point[1] / 100.0 * h))
        r_outer = max(16, int(round(min(w, h) * 0.032)))
        r_inner = max(5, int(round(min(w, h) * 0.009)))

        # 全幅细虚线辅助参考（先画白底再画红线，深浅背景都极醒目）
        draw.line([(px, 0), (px, h)], fill=(255, 255, 255, 160), width=3)
        draw.line([(px, 0), (px, h)], fill=(239, 68, 68, 210), width=1)
        draw.line([(0, py), (w, py)], fill=(255, 255, 255, 160), width=3)
        draw.line([(0, py), (w, py)], fill=(239, 68, 68, 210), width=1)

        # 外圈 + 实心红点
        draw.ellipse(
            [px - r_outer, py - r_outer, px + r_outer, py + r_outer],
            outline=(255, 255, 255, 240),
            width=6,
        )
        draw.ellipse(
            [px - r_outer, py - r_outer, px + r_outer, py + r_outer],
            outline=(239, 68, 68, 255),
            width=3,
        )
        draw.ellipse(
            [px - r_inner, py - r_inner, px + r_inner, py + r_inner],
            fill=(239, 68, 68, 255),
            outline=(255, 255, 255, 255),
            width=2,
        )

        # 目标文字标签（自动避开边界）
        if label:
            lfont = load_pil_font(max(15, int(round(min(w, h) * 0.026))))
            tb = draw.textbbox((0, 0), label, font=lfont)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            lx = px + r_outer + 8
            if lx + tw + 12 > w:
                lx = max(6, px - r_outer - tw - 16)
            ly = max(36, min(h - th - 12, py - th // 2))
            draw.rounded_rectangle([lx - 6, ly - 4, lx + tw + 6, ly + th + 4], radius=6, fill=(220, 38, 38, 235))
            draw.text((lx, ly), label, fill=(255, 255, 255, 255), font=lfont)

    # 3. 顶部诊断信息栏
    bfont = load_pil_font(max(14, int(round(min(w, h) * 0.022))))
    tb = draw.textbbox((0, 0), banner, font=bfont)
    th = tb[3] - tb[1]
    draw.rectangle([0, 0, w, th + 14], fill=(15, 23, 42, 230))
    draw.text((10, 6), banner, fill=(250, 204, 21, 255), font=bfont)

    merged = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    merged.save(dst, quality=92)


def resolve_asset(base_dir: Path, raw_path: str) -> Path:
    """支持相对路径按 storyboard 同级目录 -> 当前工作根目录 -> 上级目录依次解析，适配 .auto-cut-work/ 隔离布局。"""
    p = Path(raw_path)
    if p.is_absolute():
        return p
    for root in (base_dir, Path.cwd(), base_dir.parent):
        cand = (root / p).resolve()
        if cand.exists():
            return cand
    return (base_dir / p).resolve()


def run_verify_storyboard(storyboard_path: Path, out_dir: Path, max_side: int) -> Dict[str, Any]:
    """
    读取 storyboard.json，把全部 clicks 和 highlights 回绘到原素材精确 mediaSec 帧上，
    输出单张核验图 + 多宫格总览拼图 + 越界/缺图诊断，做到“渲染前 100% 肉眼抓错”。
    """
    if not storyboard_path.exists():
        raise FileNotFoundError(f"找不到分镜文件：{storyboard_path}")
    if not HAS_PIL:
        raise RuntimeError("坐标回绘核验需要 Pillow (PIL)，请先安装 pillow。")

    base_dir = storyboard_path.parent
    data = json.loads(storyboard_path.read_text(encoding="utf-8-sig"))
    scenes = data.get("scenes", []) or []

    media_cache: Dict[str, Tuple[Optional[float], int, int]] = {}
    verified_items: List[Dict[str, Any]] = []
    sheet_entries: List[Tuple[Path, str]] = []
    issues: List[str] = []

    for s_idx, sc in enumerate(scenes, start=1):
        sid = str(sc.get("id") or f"scene-{s_idx:02d}")
        raw_media = str(sc.get("mediaPath") or "").strip()
        if not raw_media:
            continue

        sc_start = float(sc.get("startSec", 0.0))
        vid_start = float(sc.get("videoStartSec", 0.0))
        rate = float(sc.get("playbackRate", 1.0) or 1.0)

        clicks = sc.get("clicks", []) or []
        highlights = sc.get("highlights", []) or []
        if not clicks and not highlights:
            continue

        media_file = resolve_asset(base_dir, raw_media)
        if not media_file.exists():
            issues.append(f"[{sid}] 素材文件不存在：{raw_media}")
            continue

        key = str(media_file)
        if key not in media_cache:
            media_cache[key] = probe_media_info(media_file)
        duration, src_w, src_h = media_cache[key]
        is_image = media_file.suffix.lower() in IMAGE_EXTS

        def process_target(
            kind: str,
            idx: int,
            target_sec: float,
            explicit_media_sec: Optional[float],
            point: Optional[Tuple[float, float]],
            box: Optional[Tuple[float, float, float, float]],
            label: str,
        ) -> None:
            computed_m_sec = None if is_image else round(vid_start + (target_sec - sc_start) * rate, 3)
            used_m_sec = None if is_image else (explicit_media_sec if explicit_media_sec is not None else computed_m_sec)

            status = "ok"
            note = ""
            if not is_image and used_m_sec is not None:
                if used_m_sec < -0.05 or (duration is not None and used_m_sec > duration + 0.05):
                    status = "out_of_range"
                    note = f"mediaSec={used_m_sec:.2f}s 超出素材时长 {duration:.2f}s"
                    issues.append(f"[{sid} {kind}#{idx}] {note}")
                elif explicit_media_sec is not None and computed_m_sec is not None and abs(explicit_media_sec - computed_m_sec) > 0.25:
                    status = "time_drift"
                    note = f"显式 mediaSec={explicit_media_sec:.2f}s 与时间轴换算 {computed_m_sec:.2f}s 偏差超过 0.25s"
                    issues.append(f"[{sid} {kind}#{idx}] {note}")

            clamp_m_sec = None
            if not is_image and used_m_sec is not None:
                clamp_m_sec = max(0.0, min(used_m_sec, max(0.0, (duration or used_m_sec) - 0.05)))

            out_img = out_dir / f"{sid}_{kind}{idx:02d}_t{target_sec:.2f}s.jpg"
            coord_txt = f"({point[0]:.1f}%, {point[1]:.1f}%)" if point else ""
            if box:
                coord_txt += f" box[{box[0]:.1f},{box[1]:.1f},{box[2]:.1f},{box[3]:.1f}]"
            time_txt = f"at={target_sec:.2f}s" + (f" -> media={used_m_sec:.2f}s" if used_m_sec is not None else " (IMG)")
            banner = f"{sid} {kind}#{idx} | {time_txt} | {coord_txt}"
            if note:
                banner += f" | WARN: {note}"

            with tempfile.TemporaryDirectory() as td:
                raw_path = Path(td) / "frame.jpg"
                if extract_raw_frame(media_file, raw_path, timestamp=clamp_m_sec):
                    with Image.open(raw_path) as im:
                        draw_target_overlay(im, out_img, point=point, box=box, label=label, banner=banner, max_side=max_side)

            if out_img.exists():
                sheet_entries.append((out_img, f"{sid} {kind}#{idx} {label or ''} {coord_txt}"))
            verified_items.append(
                {
                    "sceneId": sid,
                    "kind": kind,
                    "index": idx,
                    "mediaPath": raw_media,
                    "sourceSize": [src_w, src_h],
                    "atSec": target_sec,
                    "computedMediaSec": computed_m_sec,
                    "usedMediaSec": used_m_sec,
                    "point": list(point) if point else None,
                    "box": list(box) if box else None,
                    "label": label,
                    "status": status,
                    "note": note,
                    "verifyImage": str(out_img) if out_img.exists() else None,
                }
            )

        for c_idx, ck in enumerate(clicks, start=1):
            at_sec = float(ck.get("atSec", sc_start))
            m_sec = float(ck["mediaSec"]) if ck.get("mediaSec") is not None else None
            cx = float(ck.get("x", 50.0))
            cy = float(ck.get("y", 50.0))
            box_val = None
            if ck.get("w") is not None and ck.get("h") is not None:
                bw, bh = float(ck["w"]), float(ck["h"])
                box_val = (cx - bw / 2.0, cy - bh / 2.0, bw, bh)
            elif isinstance(ck.get("box"), dict):
                b = ck["box"]
                box_val = (float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"]))
            label = str(ck.get("label") or ck.get("targetText") or f"click#{c_idx}")
            process_target("click", c_idx, at_sec, m_sec, (cx, cy), box_val, label)

        for h_idx, hl in enumerate(highlights, start=1):
            hs = float(hl.get("startSec", sc_start))
            he = float(hl.get("endSec", hs + 1.0))
            mid = round((hs + he) / 2.0, 2)
            m_sec = float(hl["mediaSec"]) if hl.get("mediaSec") is not None else None
            b = hl.get("box") or {}
            if all(k in b for k in ("x", "y", "w", "h")):
                bx, by, bw, bh = float(b["x"]), float(b["y"]), float(b["w"]), float(b["h"])
                pt = (bx + bw / 2.0, by + bh / 2.0)
                box_val = (bx, by, bw, bh)
            else:
                pt = None
                box_val = None
            label = str(hl.get("label") or hl.get("targetText") or f"hl#{h_idx}")
            process_target("hl", h_idx, mid, m_sec, pt, box_val, label)

    # 每 12 张拼一张总览图，保证每格清晰可辨
    sheets: List[str] = []
    chunk_size = 12
    for i in range(0, len(sheet_entries), chunk_size):
        chunk = sheet_entries[i : i + chunk_size]
        sheet_file = out_dir / f"verify_sheet_{i // chunk_size + 1}.jpg"
        built = build_contact_sheet(chunk, sheet_file, cols=4, cell_max_w=380, cell_max_h=560)
        if built:
            sheets.append(str(built))

    return {
        "mode": "verify-storyboard",
        "storyboard": str(storyboard_path),
        "total_targets": len(verified_items),
        "issues_count": len(issues),
        "issues": issues,
        "verify_sheets": sheets,
        "targets": verified_items,
    }


def parse_crop_arg(raw: str) -> Optional[Tuple[float, float, float, float]]:
    if not raw.strip():
        return None
    parts = [float(x.strip()) for x in raw.split(",") if x.strip()]
    if len(parts) != 4:
        raise ValueError("--crop 格式必须为 x,y,w,h（百分比 0-100，例如 10,60,80,35）")
    return parts[0], parts[1], parts[2], parts[3]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="高精度坐标网格抽帧 / 局部放大精读 / 时间轴扫描 / 渲染前坐标回绘核验"
    )
    parser.add_argument("--input", default="", help="录屏视频或截图路径（网格抽帧 / 局部放大 / 时间轴扫描模式）")
    parser.add_argument(
        "--times",
        default="",
        help="视频抽帧时间点（逗号分隔秒数，例如 2,6,12,18；留空则按总时长均匀抽样；输入是图片时忽略）",
    )
    parser.add_argument("--samples", type=int, default=5, help="未指定 --times 时的默认均匀抽帧数（默认 5）")
    parser.add_argument(
        "--crop",
        default="",
        help="可选：局部放大精读区域 x,y,w,h（百分比 0-100，例如 20,70,60,25），输出带原图绝对坐标的 2%% 细分网格",
    )
    parser.add_argument("--scan-start", type=float, default=None, help="视频时间轴扫描起始秒数")
    parser.add_argument("--scan-end", type=float, default=None, help="视频时间轴扫描结束秒数")
    parser.add_argument("--scan-step", type=float, default=0.5, help="视频时间轴扫描步长秒数（默认 0.5s）")
    parser.add_argument(
        "--verify-storyboard",
        default="",
        help="渲染前坐标回绘核验模式：传入 storyboard.json，把全部 clicks/highlights 画回原素材精准 mediaSec 帧上供肉眼复核",
    )
    parser.add_argument(
        "--mark",
        default="",
        help="可选：单帧即时回绘核验点位 x,y（百分比 0-100，例如 65.5,31.0），直接在该帧画十字准星核验",
    )
    parser.add_argument(
        "--mark-label",
        default="target",
        help="配合 --mark 使用的标签文字",
    )
    parser.add_argument("--max-side", type=int, default=1280, help="输出图片最大边长像素（默认 1280）")
    parser.add_argument("--out-dir", default=".auto-cut-work/locate-grid", help="输出目录（默认 .auto-cut-work/locate-grid）")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 模式 A：渲染前坐标回绘核验
    if args.verify_storyboard.strip():
        result = run_verify_storyboard(
            Path(args.verify_storyboard).resolve(),
            out_dir=out_dir,
            max_side=args.max_side,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if not args.input.strip():
        raise ValueError("必须传入 --input（抽帧/扫描）或 --verify-storyboard（渲染前坐标回绘核验）。")

    src = Path(args.input).resolve()
    if not src.exists():
        raise FileNotFoundError(f"找不到输入文件：{src}")

    # 模式 B：视频时间轴扫描拼图
    if args.scan_start is not None or args.scan_end is not None:
        duration, _, _ = probe_media_info(src)
        s_start = args.scan_start if args.scan_start is not None else 0.0
        s_end = args.scan_end if args.scan_end is not None else (duration or s_start + 5.0)
        result = run_timeline_scan(src, out_dir, s_start, s_end, args.scan_step, args.max_side)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    # 模式 B2：单帧即时回绘十字准星核验（--mark x,y）
    if args.mark.strip():
        if not HAS_PIL:
            raise RuntimeError("--mark 即时回绘核验需要 Pillow (PIL)。")
        mparts = [float(v.strip()) for v in args.mark.split(",") if v.strip()]
        if len(mparts) != 2:
            raise ValueError("--mark 格式必须为 x,y（百分比 0-100，例如 52.0,68.5）")
        duration, src_w, src_h = probe_media_info(src)
        is_image = src.suffix.lower() in IMAGE_EXTS
        ts = None if is_image else (float(args.times.split(",")[0].strip()) if args.times.strip() else 0.0)
        dst = out_dir / f"{src.stem}_mark_{mparts[0]:.1f}_{mparts[1]:.1f}.jpg"
        with tempfile.TemporaryDirectory() as td:
            raw_path = Path(td) / "raw.jpg"
            if extract_raw_frame(src, raw_path, timestamp=ts):
                with Image.open(raw_path) as im:
                    banner = f"{src.name} ({src_w}x{src_h})" + (f" @ {ts:.2f}s" if ts is not None else " (IMG)") + f" | ({mparts[0]:.1f}%, {mparts[1]:.1f}%)"
                    draw_target_overlay(im, dst, point=(mparts[0], mparts[1]), box=None, label=args.mark_label, banner=banner, max_side=args.max_side)
        print(
            json.dumps(
                {
                    "mode": "mark-verify",
                    "input": str(src),
                    "source_size": [src_w, src_h],
                    "timestamp": ts,
                    "point": mparts,
                    "verify_image": str(dst) if dst.exists() else None,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    # 模式 C：高精度网格抽帧（支持可选局部放大 --crop）
    crop_pct = parse_crop_arg(args.crop)
    duration, src_w, src_h = probe_media_info(src)
    is_image = src.suffix.lower() in IMAGE_EXTS
    outputs: List[str] = []
    suffix_tag = "_crop_grid" if crop_pct else "_grid"

    if is_image:
        dst = out_dir / f"{src.stem}{suffix_tag}.jpg"
        if render_grid_for_source(src, dst, src_w, src_h, max_side=args.max_side, timestamp=None, crop_pct=crop_pct):
            outputs.append(str(dst))
    else:
        if args.times.strip():
            times = [float(t.strip()) for t in args.times.split(",") if t.strip()]
        elif duration and duration > 0.5:
            count = max(1, args.samples)
            if count == 1:
                times = [round(duration * 0.5, 2)]
            else:
                times = [round(duration * (0.1 + 0.8 * i / (count - 1)), 2) for i in range(count)]
        else:
            times = [0.5]

        for t in times:
            if duration and t >= duration:
                t = max(0.0, duration - 0.1)
            dst = out_dir / f"{src.stem}_t{t:05.2f}s{suffix_tag}.jpg"
            try:
                if render_grid_for_source(src, dst, src_w, src_h, max_side=args.max_side, timestamp=t, crop_pct=crop_pct):
                    outputs.append(str(dst))
            except subprocess.CalledProcessError:
                pass

    print(
        json.dumps(
            {
                "mode": "crop-grid" if crop_pct else "fine-grid",
                "input": str(src),
                "source_size": [src_w, src_h],
                "duration_sec": round(duration, 2) if duration else None,
                "crop_pct": list(crop_pct) if crop_pct else None,
                "grid_images": outputs,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
