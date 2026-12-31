#!/usr/bin/env python3
"""
第 3 步参考视频逆向复刻与 A/B 对比辅助脚本（纯 FFmpeg + Python 标准库，零第三方依赖）
提供 3 个核心子命令，最大化参考视频与动效库的复刻还原度：
1. keyframes : 抽取参考视频切镜关键帧 + 精确时间戳（MM:SS.ms）+ 总览拼图与平均切镜节奏估算
2. strip     : 针对典型动效时间点以 12fps 连抽 12 帧并烧录毫秒时间戳，拼成 4×3 动作分解条，
               便于逆向分析每个元素的运动轨迹、进场时刻、持续时长与 Cubic-Bezier / spring 缓动曲线
3. compare   : 将“参考帧（REF）”与“我方复刻帧（GEN）”自动等高拼成左右 A/B 对比图，
               供 Agent 用 read_file 亲眼核对配色、字号排版、圆角阴影与动效相位并原地精修
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def find_fontfile() -> Optional[str]:
    candidates = [
        Path("C:/Windows/Fonts/consola.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return str(p).replace("\\", "/").replace(":", "\\:")
    if shutil.which("fc-match"):
        try:
            out = subprocess.check_output(
                ["fc-match", "-f", "%{file}", "monospace"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=5,
            ).strip()
            if out and Path(out).exists():
                return out.replace("\\", "/").replace(":", "\\:")
        except Exception:
            pass
    return None


def probe_video_info(src: Path) -> Dict[str, Any]:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=width,height,avg_frame_rate,r_frame_rate",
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
    duration = float(dur_raw) if dur_raw not in (None, "N/A", "") else 0.0
    streams = info.get("streams", [])
    w = int(streams[0].get("width", 1280)) if streams else 1280
    h = int(streams[0].get("height", 720)) if streams else 720
    fps = 30.0
    if streams:
        for key in ("avg_frame_rate", "r_frame_rate"):
            raw = str(streams[0].get(key, "") or "")
            if "/" in raw:
                n_s, d_s = raw.split("/", 1)
                try:
                    n, d = float(n_s), float(d_s)
                    if d > 0 and n > 0 and 10 <= n / d <= 120:
                        fps = round(n / d, 3)
                        break
                except ValueError:
                    pass
    return {"duration": duration, "width": w, "height": h, "fps": fps}


def detect_scene_timestamps(src: Path, threshold: float, max_frames: int, duration: float) -> List[float]:
    """用 FFmpeg select(scene) 探测切镜时间戳；若检测点过少则自动按时长均匀补齐。"""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(src),
        "-vf",
        f"select='gt(scene,{threshold})',showinfo",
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
    pts = [float(x) for x in re.findall(r"pts_time:(\d+(?:\.\d+)?)", proc.stderr)]
    # 始终包含开场 0.4s 作为第 1 个参考点，并去重极近点（< 0.6s）
    raw_times = [min(0.4, max(0.05, duration * 0.05))] + pts
    dedup: List[float] = []
    for t in sorted(raw_times):
        if duration > 0 and t >= duration - 0.1:
            continue
        if not dedup or (t - dedup[-1] >= 0.6):
            dedup.append(round(t, 2))

    # 若检测点太少（如纯信息图渐变无硬切），均匀补齐到至少 min(8, max_frames) 帧
    min_target = min(8, max_frames)
    if len(dedup) < min_target and duration > 1.0:
        uniform = [
            round(duration * (0.06 + 0.88 * i / max(1, min_target - 1)), 2)
            for i in range(min_target)
        ]
        merged = sorted(dedup + uniform)
        dedup = []
        for t in merged:
            if not dedup or (t - dedup[-1] >= 0.45):
                dedup.append(t)

    if len(dedup) > max_frames:
        picked = sorted({round(i * (len(dedup) - 1) / max(1, max_frames - 1)) for i in range(max_frames)})
        dedup = [dedup[i] for i in picked]
    return dedup


def fmt_ts(sec: float) -> str:
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:05.2f}"


def esc_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def extract_labeled_frame(
    src: Path,
    timestamp: Optional[float],
    dst: Path,
    label: str,
    target_w: int,
    fontfile: Optional[str],
) -> bool:
    vf_parts = [f"scale='min({target_w},iw)':-2"]
    if fontfile and label:
        safe_lbl = esc_drawtext(label)
        vf_parts.append(
            f"drawtext=fontfile='{fontfile}':expansion=none:text='{safe_lbl}':"
            "x=10:y=10:fontsize=20:fontcolor=white:box=1:boxcolor=black@0.72:boxborderw=6"
        )
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if timestamp is not None:
        cmd += ["-ss", f"{timestamp:.3f}"]
    cmd += ["-i", str(src), "-vf", ",".join(vf_parts), "-frames:v", "1", "-update", "1", str(dst)]
    try:
        subprocess.run(cmd, check=True)
        return dst.exists()
    except subprocess.CalledProcessError:
        return False


def build_contact_sheet(images: List[Path], out_sheet: Path, cols: int = 3, tile_w: int = 480) -> bool:
    """将多张已带时间戳的图片拼成一张总览图集（单图可让 AI 一眼通览全片）。"""
    if not images:
        return False
    rows = max(1, math.ceil(len(images) / cols))
    # 通过 concat demuxer 或顺序输入拼 tile
    tmp_dir = Path(tempfile.mkdtemp(prefix="sheet_"))
    try:
        norm_imgs: List[Path] = []
        for idx, img in enumerate(images, start=1):
            norm = tmp_dir / f"n_{idx:03d}.jpg"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(img),
                    "-vf",
                    f"scale={tile_w}:-2",
                    "-frames:v",
                    "1",
                    "-update",
                    "1",
                    str(norm),
                ],
                check=True,
            )
            norm_imgs.append(norm)

        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        for p in norm_imgs:
            cmd += ["-i", str(p)]
        inputs_tag = "".join(f"[{i}:v]" for i in range(len(norm_imgs)))
        fc = f"{inputs_tag}concat=n={len(norm_imgs)}:v=1:a=0,tile={cols}x{rows}:padding=6:margin=6:color=0x1e293b[out]"
        cmd += ["-filter_complex", fc, "-map", "[out]", "-frames:v", "1", "-update", "1", str(out_sheet)]
        subprocess.run(cmd, check=True)
        return out_sheet.exists()
    except subprocess.CalledProcessError:
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def cmd_keyframes(args: argparse.Namespace) -> None:
    src = Path(args.input).resolve()
    if not src.exists():
        raise FileNotFoundError(f"找不到参考视频：{src}")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    info = probe_video_info(src)
    duration = float(info["duration"])
    times = detect_scene_timestamps(src, threshold=args.scene_threshold, max_frames=args.max_frames, duration=duration)
    fontfile = find_fontfile()

    frames: List[Dict[str, Any]] = []
    frame_paths: List[Path] = []
    for idx, t in enumerate(times, start=1):
        label = f"#{idx:02d}  {fmt_ts(t)}"
        dst = out_dir / f"key_{idx:02d}_t{t:06.2f}s.jpg"
        if extract_labeled_frame(src, t, dst, label=label, target_w=args.width, fontfile=fontfile):
            frames.append({"index": idx, "sec": t, "timestamp": fmt_ts(t), "image": str(dst)})
            frame_paths.append(dst)

    sheet_path = out_dir / "keyframes_sheet.jpg"
    sheet_ok = build_contact_sheet(frame_paths, sheet_path, cols=args.cols, tile_w=520)

    intervals = [round(times[i] - times[i - 1], 2) for i in range(1, len(times)) if times[i] > times[i - 1]]
    avg_cut = round(sum(intervals) / len(intervals), 2) if intervals else round(duration, 2)

    print(
        json.dumps(
            {
                "mode": "keyframes",
                "input": str(src),
                "video_info": info,
                "avg_cut_interval_sec": avg_cut,
                "keyframes_count": len(frames),
                "contact_sheet": str(sheet_path) if sheet_ok else None,
                "frames": frames,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def cmd_strip(args: argparse.Namespace) -> None:
    src = Path(args.input).resolve()
    if not src.exists():
        raise FileNotFoundError(f"找不到参考视频：{src}")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    info = probe_video_info(src)
    duration = float(info["duration"])
    fontfile = find_fontfile()

    if args.times.strip():
        centers = [float(x.strip()) for x in args.times.split(",") if x.strip()]
    else:
        # 未指定时间点时，默认取开场进场(0.1s)与中段切镜处
        centers = [0.1, round(duration * 0.35, 2)] if duration > 4.0 else [0.1]

    cols = args.cols
    rows = args.rows
    total_tiles = cols * rows
    window = max(0.3, float(args.window))
    step = window / max(1, total_tiles - 1)

    strips: List[Dict[str, Any]] = []
    for s_idx, start_t in enumerate(centers, start=1):
        t0 = max(0.0, start_t)
        if duration > 0 and t0 + window > duration:
            t0 = max(0.0, duration - window - 0.05)

        tmp_dir = Path(tempfile.mkdtemp(prefix="strip_"))
        try:
            tile_imgs: List[Path] = []
            sample_secs: List[float] = []
            for k in range(total_tiles):
                tk = round(t0 + k * step, 3)
                rel_ms = int(round(k * step * 1000))
                lbl = f"F{k+1:02d} +{rel_ms}ms ({fmt_ts(tk)})"
                img_k = tmp_dir / f"f_{k:02d}.jpg"
                if extract_labeled_frame(src, tk, img_k, label=lbl, target_w=args.tile_width, fontfile=fontfile):
                    tile_imgs.append(img_k)
                    sample_secs.append(tk)

            out_strip = out_dir / f"motion_strip_{s_idx:02d}_t{t0:05.2f}s.jpg"
            ok = build_contact_sheet(tile_imgs, out_strip, cols=cols, tile_w=args.tile_width)
            if ok:
                strips.append(
                    {
                        "index": s_idx,
                        "start_sec": round(t0, 2),
                        "window_sec": round(window, 2),
                        "effective_fps": round(total_tiles / window, 1),
                        "grid": f"{cols}x{rows}",
                        "timestamps_sec": sample_secs,
                        "image": str(out_strip),
                    }
                )
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    print(
        json.dumps(
            {
                "mode": "strip",
                "input": str(src),
                "strips_count": len(strips),
                "strips": strips,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def cmd_compare(args: argparse.Namespace) -> None:
    ref_path = Path(args.ref).resolve()
    gen_path = Path(args.gen).resolve()
    if not ref_path.exists():
        raise FileNotFoundError(f"找不到参考源：{ref_path}")
    if not gen_path.exists():
        raise FileNotFoundError(f"找不到复刻源：{gen_path}")

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fontfile = find_fontfile()

    tmp_dir = Path(tempfile.mkdtemp(prefix="ab_cmp_"))
    try:
        ref_is_img = ref_path.suffix.lower() in IMAGE_EXTS
        gen_is_img = gen_path.suffix.lower() in IMAGE_EXTS
        ref_sec = None if ref_is_img else float(args.ref_sec)
        gen_sec = None if gen_is_img else float(args.gen_sec)

        ref_img = tmp_dir / "ref.jpg"
        gen_img = tmp_dir / "gen.jpg"
        ref_label = args.ref_label + (f"  ({fmt_ts(ref_sec)})" if ref_sec is not None else "")
        gen_label = args.gen_label + (f"  ({fmt_ts(gen_sec)})" if gen_sec is not None else "")

        # 等高缩放后左右 hstack，并加 8px 分隔线，方便肉眼一图对比配色/字体/圆角/动效相位
        def prep_side(src: Path, sec: Optional[float], dst: Path, lbl: str, bar_color: str) -> None:
            vf_parts = [f"scale=-2:{args.height}", "pad=iw:ih+44:0:44:color=" + bar_color]
            if fontfile:
                vf_parts.append(
                    f"drawtext=fontfile='{fontfile}':expansion=none:text='{esc_drawtext(lbl)}':"
                    "x=16:y=12:fontsize=22:fontcolor=white"
                )
            cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            if sec is not None:
                cmd += ["-ss", f"{sec:.3f}"]
            cmd += ["-i", str(src), "-vf", ",".join(vf_parts), "-frames:v", "1", "-update", "1", str(dst)]
            subprocess.run(cmd, check=True)

        prep_side(ref_path, ref_sec, ref_img, ref_label, "0x1e3a8a")
        prep_side(gen_path, gen_sec, gen_img, gen_label, "0x0f766e")

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(ref_img),
                "-i",
                str(gen_img),
                "-filter_complex",
                "[0:v]pad=iw+8:ih:0:0:color=0xfacc15[left];[left][1:v]hstack=inputs=2[out]",
                "-map",
                "[out]",
                "-frames:v",
                "1",
                "-update",
                "1",
                str(out_path),
            ],
            check=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print(
        json.dumps(
            {
                "mode": "compare",
                "ref": str(ref_path),
                "gen": str(gen_path),
                "output_image": str(out_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="参考视频带时间戳关键帧拆解、12fps 动效条与 A/B 对比精修工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_key = sub.add_parser("keyframes", help="抽取参考视频切镜关键帧、精确时间戳与总览拼图")
    p_key.add_argument("--input", required=True, help="参考视频路径")
    p_key.add_argument("--out-dir", default=".auto-cut-work/ref-frames", help="输出目录（默认 .auto-cut-work/ref-frames）")
    p_key.add_argument("--scene-threshold", type=float, default=0.22, help="切镜检测灵敏度（默认 0.22）")
    p_key.add_argument("--max-frames", type=int, default=12, help="最多抽取关键帧数（默认 12）")
    p_key.add_argument("--width", type=int, default=960, help="单帧最大宽度（默认 960）")
    p_key.add_argument("--cols", type=int, default=3, help="总览拼图列数（默认 3）")
    p_key.set_defaults(func=cmd_keyframes)

    p_strip = sub.add_parser("strip", help="抽取带毫秒时间戳的 4x3 高频动效分解条（逆向轨迹/时长/Cubic-Bezier）")
    p_strip.add_argument("--input", required=True, help="参考视频路径")
    p_strip.add_argument("--times", default="", help="动效起始秒数（逗号分隔，如 0.2,4.5,11.2；留空自动采样）")
    p_strip.add_argument("--window", type=float, default=0.9, help="每个动效条采样窗口秒数（默认 0.9s）")
    p_strip.add_argument("--cols", type=int, default=4, help="网格列数（默认 4）")
    p_strip.add_argument("--rows", type=int, default=3, help="网格行数（默认 3，4x3 共 12 帧）")
    p_strip.add_argument("--tile-width", type=int, default=480, help="每格宽度像素（默认 480）")
    p_strip.add_argument("--out-dir", default=".auto-cut-work/ref-frames", help="输出目录（默认 .auto-cut-work/ref-frames）")
    p_strip.set_defaults(func=cmd_strip)

    p_cmp = sub.add_parser("compare", help="把参考帧与我方复刻帧拼成左右 A/B 对比图，用于逐项找差异修正")
    p_cmp.add_argument("--ref", required=True, help="参考图片或参考视频路径")
    p_cmp.add_argument("--ref-sec", type=float, default=1.0, help="当 --ref 为视频时抽取的秒数（默认 1.0）")
    p_cmp.add_argument("--gen", required=True, help="我方复刻图片或复刻视频路径")
    p_cmp.add_argument("--gen-sec", type=float, default=1.0, help="当 --gen 为视频时抽取的秒数（默认 1.0）")
    p_cmp.add_argument("--ref-label", default="REF (参考基准)", help="左侧参考标签")
    p_cmp.add_argument("--gen-label", default="GEN (本次复刻)", help="右侧复刻标签")
    p_cmp.add_argument("--height", type=int, default=540, help="对比图单侧画面高度（默认 540）")
    p_cmp.add_argument("--output", default=".auto-cut-work/ref-frames/compare_ab.jpg", help="输出对比图路径")
    p_cmp.set_defaults(func=cmd_compare)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
