#!/usr/bin/env python3
"""
阶段 3 渲染前硬卡点校验脚本
校验项：
1. 基础画幅与帧率校验（width / height / fps 合法性）
2. userOverrides 落位校验（用户在提示词中指定的画幅/PiP 覆盖项是否真正生效写入顶层配置）
3. 场景时间轴合法性校验（endSec > startSec、禁止场景重叠、告警时间空洞）
4. 画面定位与点击校验（clicks & highlights）：
   - clicks 的 atSec 必须落在所属场景时间区间内，x/y 必须为有效 0-100 百分比坐标；
   - 绑定视频素材时，通过 ffprobe 自动换算 mediaSec = videoStartSec + (atSec - startSec) * playbackRate，
     强校验 mediaSec 不越界，且显式 mediaSec 与换算值偏差不得超过 0.25s（防止画面未切到或已切走就提前/延后触发点击）；
   - 带定位的场景建议声明与原素材一致的 mediaWidth / mediaHeight，确保 MediaStage 0 偏差坐标系对齐；
   - 同一场景内同类定位目标严格互斥且落在所属场景时间区间内；允许全片按语义层次自由搭配不同视觉引导形态。
5. 严禁多场景视频全部使用单一全屏版式（full / full-speaker）
6. 本地引用素材存在性校验（voiceoverVideo、subtitleSrt、mediaPath、bgm.path、icons[].iconPath，可用 --skip-file-check 跳过）
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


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


def probe_media_meta(media_path: Path) -> Tuple[Optional[float], Optional[int], Optional[int]]:
    """探测素材 (duration_sec, display_width, display_height)。自动处理图片 EXIF 旋转与视频 rotation 旋转元数据。"""
    is_img = media_path.suffix.lower() in IMAGE_EXTS
    if is_img:
        try:
            from PIL import Image, ImageOps

            with Image.open(media_path) as im:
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
                str(media_path),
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
            w = int(st.get("width")) if st.get("width") else None
            h = int(st.get("height")) if st.get("height") else None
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
            if w and h and int(round(abs(rot))) % 180 == 90:
                w, h = h, w
            return duration, w, h
        return duration, None, None
    except Exception:
        return None, None, None


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="渲染前强校验 storyboard.json（画幅/覆盖项/点击与标注时间空间精准映射/素材存在性）"
    )
    parser.add_argument("--storyboard", default=".auto-cut-work/storyboard.json", help="分镜 JSON 路径（默认 .auto-cut-work/storyboard.json）")
    parser.add_argument("--skip-file-check", action="store_true", help="跳过本地素材文件存在性检查（仅用于草稿阶段）")
    args = parser.parse_args()

    path = Path(args.storyboard).resolve()
    if not path.exists():
        print(json.dumps({"ok": False, "errors": [f"找不到分镜文件：{path}"], "warnings": []}, ensure_ascii=False, indent=2))
        sys.exit(1)

    base_dir = path.parent
    data: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8-sig"))
    scenes = data.get("scenes", [])
    errors: List[str] = []
    warnings: List[str] = []
    media_cache: Dict[str, Tuple[Optional[float], Optional[int], Optional[int]]] = {}

    # 1. 画幅与帧率合法性校验
    width = data.get("width")
    height = data.get("height")
    fps = data.get("fps")
    if not isinstance(width, (int, float)) or width < 320:
        errors.append(f"画幅宽度 width 无效：{width}。")
    if not isinstance(height, (int, float)) or height < 320:
        errors.append(f"画幅高度 height 无效：{height}。")
    if not isinstance(fps, (int, float)) or not (10 <= fps <= 120):
        errors.append(f"帧率 fps 无效：{fps}（应在 10~120 之间）。")

    # 2. userOverrides 落位核验（防止记录了用户需求却未覆盖到实际渲染字段）
    overrides = data.get("userOverrides") or {}
    pip = data.get("pip") or {}
    if overrides.get("aspectRatio") and overrides["aspectRatio"] != data.get("aspectRatio"):
        errors.append(
            f"userOverrides.aspectRatio={overrides['aspectRatio']} 未落位到顶层 aspectRatio={data.get('aspectRatio')}！"
        )
    if overrides.get("pipEnabled") is not None and overrides["pipEnabled"] != pip.get("enabled"):
        errors.append(
            f"userOverrides.pipEnabled={overrides['pipEnabled']} 未落位到 pip.enabled={pip.get('enabled')}！"
        )
    if overrides.get("pipPosition") and overrides["pipPosition"] != pip.get("position"):
        errors.append(
            f"userOverrides.pipPosition={overrides['pipPosition']} 未落位到 pip.position={pip.get('position')}！"
        )
    if overrides.get("pipShape") and overrides["pipShape"] != pip.get("shape"):
        errors.append(
            f"userOverrides.pipShape={overrides['pipShape']} 未落位到 pip.shape={pip.get('shape')}！"
        )

    # 3. 顶层媒体文件存在性检查
    if not args.skip_file_check:
        for field in ("voiceoverVideo", "subtitleSrt"):
            val = str(data.get(field, "") or "").strip()
            if val and not resolve_asset(base_dir, val).exists():
                errors.append(f"顶层字段 {field} 指向的文件不存在：{val}")
        bgm = data.get("bgm") or {}
        if bgm.get("enabled"):
            bgm_path = str(bgm.get("path", "") or "").strip()
            if not bgm_path:
                errors.append("bgm.enabled 为 true，但 bgm.path 为空。")
            elif not resolve_asset(base_dir, bgm_path).exists():
                errors.append(f"BGM 文件不存在：{bgm_path}")

    if not scenes:
        errors.append("scenes 列表为空。")

    # 4. 逐场景校验
    layouts = set()
    used_styles = set()
    total_clicks = 0
    total_highlights = 0
    prev_scene_end = 0.0

    for s_idx, sc in enumerate(scenes):
        sid = sc.get("id", f"scene-{s_idx+1:02d}")
        layout = str(sc.get("layout", "")).lower()
        if layout:
            layouts.add(layout)

        sc_start = sc.get("startSec")
        sc_end = sc.get("endSec")
        if not isinstance(sc_start, (int, float)) or not isinstance(sc_end, (int, float)) or sc_end <= sc_start:
            errors.append(f"场景 [{sid}] 起止时间无效：startSec={sc_start}, endSec={sc_end}。")
            sc_start_f, sc_end_f = 0.0, 0.0
        else:
            sc_start_f, sc_end_f = float(sc_start), float(sc_end)
            if s_idx > 0:
                if sc_start_f < prev_scene_end - 0.05:
                    errors.append(
                        f"场景 [{sid}] (startSec={sc_start_f}) 与上一场景 (endSec={prev_scene_end}) 时间重叠！"
                    )
                elif sc_start_f > prev_scene_end + 0.25:
                    warnings.append(
                        f"场景 [{sid}] (startSec={sc_start_f}) 与上一场景 (endSec={prev_scene_end}) 之间存在 {sc_start_f - prev_scene_end:.2f}s 空洞。"
                    )
            prev_scene_end = max(prev_scene_end, sc_end_f)

        media_path_str = str(sc.get("mediaPath", "") or "").strip()
        media_dur: Optional[float] = None
        media_w: Optional[int] = None
        media_h: Optional[int] = None
        is_image = False

        # 素材与图标存在性 + 元数据探测
        if not args.skip_file_check:
            if media_path_str:
                mp = resolve_asset(base_dir, media_path_str)
                if not mp.exists():
                    errors.append(f"场景 [{sid}] mediaPath 文件不存在：{media_path_str}")
                else:
                    is_image = mp.suffix.lower() in IMAGE_EXTS
                    key = str(mp)
                    if key not in media_cache:
                        media_cache[key] = probe_media_meta(mp)
                    media_dur, media_w, media_h = media_cache[key]
            for icon in sc.get("icons", []) or []:
                ip = str(icon.get("iconPath", "") or "").strip()
                if ip and not resolve_asset(base_dir, ip).exists():
                    errors.append(f"场景 [{sid}] 图标文件不存在：{ip}")

        vid_start = float(sc.get("videoStartSec", 0.0) or 0.0)
        rate = float(sc.get("playbackRate", 1.0) or 1.0)
        if rate <= 0:
            errors.append(f"场景 [{sid}] playbackRate 必须大于 0，当前为 {rate}。")
            rate = 1.0

        clicks = sc.get("clicks", []) or []
        highlights = sc.get("highlights", []) or []
        total_clicks += len(clicks)
        total_highlights += len(highlights)

        # 若有点击或高亮定位，检查 mediaWidth / mediaHeight 是否声明以供 MediaStage 0 偏差对齐
        if (clicks or highlights) and media_path_str:
            mw_decl = sc.get("mediaWidth")
            mh_decl = sc.get("mediaHeight")
            if not mw_decl or not mh_decl:
                hint = f"（真实尺寸为 {media_w}x{media_h}）" if (media_w and media_h) else ""
                warnings.append(
                    f"场景 [{sid}] 含定位坐标但未声明 mediaWidth/mediaHeight{hint}，请写入并配合 <MediaStage> 使用以杜绝坐标偏移。"
                )
            elif media_w and media_h and (int(mw_decl) != media_w or int(mh_decl) != media_h):
                errors.append(
                    f"场景 [{sid}] 声明的 mediaWidth/mediaHeight ({mw_decl}x{mh_decl}) 与原素材真实分辨率 ({media_w}x{media_h}) 不一致！"
                )

        # 画面本体标注检查（克制按需原则）
        highlight_required = sc.get("highlightRequired") is True
        if highlight_required and not highlights and not clicks:
            errors.append(
                f"场景 [{sid}] 标记了 highlightRequired=true，但 clicks 与 highlights 均为空！"
                "请先运行 scripts/locate_frames.py 定位目标坐标并添加精准定位。"
            )

        # 4.1 逐条校验 clicks（操作事件精准定位 + 严格互斥退场）
        click_windows: List[Tuple[int, float, Optional[float]]] = []
        for c_idx, ck in enumerate(clicks, start=1):
            at_sec = ck.get("atSec")
            if not isinstance(at_sec, (int, float)):
                errors.append(f"场景 [{sid}] click #{c_idx} 缺少有效数值 atSec。")
                continue
            at_sec_f = float(at_sec)
            if sc_end_f > sc_start_f and (at_sec_f < sc_start_f - 0.05 or at_sec_f > sc_end_f + 0.05):
                errors.append(
                    f"场景 [{sid}] click #{c_idx} (atSec={at_sec_f}) 超出所属场景时间范围 ({sc_start_f}~{sc_end_f}s)！"
                )

            explicit_end: Optional[float] = None
            if ck.get("endSec") is not None:
                if not isinstance(ck.get("endSec"), (int, float)) or float(ck["endSec"]) <= at_sec_f:
                    errors.append(f"场景 [{sid}] click #{c_idx} 的 endSec 必须大于 atSec。")
                else:
                    explicit_end = float(ck["endSec"])
            elif ck.get("durationSec") is not None:
                if not isinstance(ck.get("durationSec"), (int, float)) or float(ck["durationSec"]) <= 0:
                    errors.append(f"场景 [{sid}] click #{c_idx} 的 durationSec 必须大于 0。")
                else:
                    explicit_end = at_sec_f + float(ck["durationSec"])

            if explicit_end is not None:
                dur = explicit_end - at_sec_f
                if dur > 1.8:
                    warnings.append(
                        f"场景 [{sid}] click #{c_idx} 停留时长 {dur:.2f}s 偏长（建议 0.6~1.2s），注意及时退场避免拖沓。"
                    )
                if sc_end_f > sc_start_f and explicit_end > sc_end_f + 0.05:
                    errors.append(
                        f"场景 [{sid}] click #{c_idx} 结束时刻 ({explicit_end:.2f}s) 超出所属场景结束时间 ({sc_end_f:.2f}s)，画面切换时必须同步退场！"
                    )
            click_windows.append((c_idx, at_sec_f, explicit_end))

            for k in ("x", "y"):
                val = ck.get(k)
                if not isinstance(val, (int, float)) or val < 0 or val > 100:
                    errors.append(f"场景 [{sid}] click #{c_idx} 缺少有效百分比坐标 {k} (0-100)。")

            if ck.get("w") is not None or ck.get("h") is not None:
                for k in ("w", "h"):
                    val = ck.get(k)
                    if not isinstance(val, (int, float)) or val <= 0 or val > 100:
                        errors.append(f"场景 [{sid}] click #{c_idx} 的 {k} 必须为 (0, 100] 百分比。")

            # 视频时间轴映射校验
            if media_path_str and not is_image and media_dur is not None:
                computed_m_sec = round(vid_start + (at_sec_f - sc_start_f) * rate, 3)
                if computed_m_sec < -0.05 or computed_m_sec > media_dur + 0.05:
                    errors.append(
                        f"场景 [{sid}] click #{c_idx} (atSec={at_sec_f}) 映射到素材时间 mediaSec={computed_m_sec}s，"
                        f"超出视频时长 {media_dur:.2f}s！"
                    )
                if ck.get("mediaSec") is not None:
                    explicit_m_sec = float(ck["mediaSec"])
                    if abs(explicit_m_sec - computed_m_sec) > 0.25:
                        errors.append(
                            f"场景 [{sid}] click #{c_idx} 显式 mediaSec={explicit_m_sec:.2f}s 与场景播放换算值 "
                            f"{computed_m_sec:.2f}s 偏差超过 0.25s！请调整 videoStartSec/playbackRate 或 atSec 使音画严丝合缝。"
                        )

        # 校验同一场景内相邻 clicks 严格互斥（上一个必须彻底退场后下一个才出现）
        click_windows.sort(key=lambda item: item[1])
        for i in range(len(click_windows) - 1):
            c_idx, s1, e1 = click_windows[i]
            n_idx, s2, _ = click_windows[i + 1]
            if e1 is not None and e1 > s2 - 0.02:
                errors.append(
                    f"场景 [{sid}] click #{c_idx} 退场时刻 ({e1:.2f}s) 晚于 click #{n_idx} 触发时刻 ({s2:.2f}s)，"
                    "导致新旧点击动效同屏重叠残留！请缩短前一次停留时长或用 resolveExclusiveWindow 硬截断。"
                )
            elif e1 is None and (s2 - s1) < 1.0:
                warnings.append(
                    f"场景 [{sid}] click #{c_idx} ({s1:.2f}s) 与 click #{n_idx} ({s2:.2f}s) 间隔仅 {s2 - s1:.2f}s，"
                    "请显式设置 endSec/durationSec 并在 Remotion 中用 resolveExclusiveWindow 确保前一个彻底退场。"
                )

        # 4.2 逐条校验 highlights
        prev_hl_end = -1.0
        for idx, hl in enumerate(highlights):
            s = float(hl.get("startSec", -1))
            e = float(hl.get("endSec", -1))
            style = hl.get("style", "")
            box = hl.get("box", {}) or {}

            if e <= s:
                errors.append(f"场景 [{sid}] highlight #{idx+1} 时间无效：startSec={s}, endSec={e}。")
            if sc_end_f > sc_start_f and (s < sc_start_f - 0.1 or e > sc_end_f + 0.1):
                warnings.append(
                    f"场景 [{sid}] highlight #{idx+1} ({s}~{e}s) 超出所属场景时间范围 ({sc_start_f}~{sc_end_f}s)。"
                )
            if prev_hl_end > 0 and s < prev_hl_end - 1e-6:
                errors.append(
                    f"场景 [{sid}] highlight #{idx+1} (start={s}) 与前一个标注 (end={prev_hl_end}) 时间重叠，违反框体互斥原则！"
                )
            prev_hl_end = max(prev_hl_end, e)

            if not isinstance(style, str) or not style.strip():
                errors.append(
                    f"场景 [{sid}] highlight #{idx+1} 缺少非空 style 标识（请按本片视觉风格自由命名并全片统一）。"
                )
            else:
                used_styles.add(style.strip())

            for k in ("x", "y", "w", "h"):
                val = box.get(k)
                if not isinstance(val, (int, float)) or val < 0 or val > 100:
                    errors.append(f"场景 [{sid}] highlight #{idx+1} 缺少有效百分比坐标 box.{k} (0-100)。")

            if media_path_str and not is_image and media_dur is not None and e > s:
                mid = (s + e) / 2.0
                computed_m_sec = round(vid_start + (mid - sc_start_f) * rate, 3)
                if computed_m_sec < -0.05 or computed_m_sec > media_dur + 0.05:
                    errors.append(
                        f"场景 [{sid}] highlight #{idx+1} 中点映射到素材时间 mediaSec={computed_m_sec}s，超出视频时长 {media_dur:.2f}s！"
                    )
                if hl.get("mediaSec") is not None:
                    explicit_m_sec = float(hl["mediaSec"])
                    if abs(explicit_m_sec - computed_m_sec) > 0.25:
                        errors.append(
                            f"场景 [{sid}] highlight #{idx+1} 显式 mediaSec={explicit_m_sec:.2f}s 与换算值 "
                            f"{computed_m_sec:.2f}s 偏差超过 0.25s！"
                        )

        # 4.3 跨类型时间交叉仅作温和提醒（不硬拦截合理的多层次动效叠加）
        all_overlays: List[Tuple[str, float, float]] = []
        for c_idx, s1, e1 in click_windows:
            if e1 is not None:
                all_overlays.append((f"click #{c_idx}", s1, e1))
        for h_idx, hl in enumerate(highlights, start=1):
            hs = float(hl.get("startSec", -1))
            he = float(hl.get("endSec", -1))
            if he > hs >= 0:
                all_overlays.append((f"highlight #{h_idx}", hs, he))
        all_overlays.sort(key=lambda item: item[1])
        for i in range(len(all_overlays) - 1):
            name1, _, end1 = all_overlays[i]
            name2, start2, _ = all_overlays[i + 1]
            if name1.split()[0] != name2.split()[0] and end1 > start2 - 0.02:
                warnings.append(
                    f"场景 [{sid}] {name1} 退场时刻 ({end1:.2f}s) 与 {name2} 入场时刻 ({start2:.2f}s) 存在时间交叉，"
                    "请确认两者位于不同视觉层次且不会互相遮挡打架。"
                )

    if len(scenes) >= 3 and layouts and layouts.issubset({"full", "full-speaker"}):
        warnings.append(f"所有场景全部为全屏单一版式 {sorted(layouts)}，建议按内容节奏适当增加构图变化（纯访谈/全屏展示类可忽略）。")

    ok = len(errors) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "scenes_checked": len(scenes),
                "clicks_checked": total_clicks,
                "highlights_checked": total_highlights,
                "layouts": sorted(layouts),
                "highlight_styles": sorted(used_styles),
                "errors": errors,
                "warnings": warnings,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
