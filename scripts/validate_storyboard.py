#!/usr/bin/env python3
"""
阶段 3 渲染前硬卡点校验脚本
校验项：
1. 基础画幅与帧率校验（width / height / fps 合法性）
2. userOverrides 落位校验（用户在提示词中指定的画幅/PiP 覆盖项是否真正生效写入顶层配置）
3. 场景时间轴合法性校验（endSec > startSec、禁止场景重叠、告警时间空洞）
4. 录屏/细节截图画面本体标注校验：默认要求至少 1 条带有效 {x, y, w, h} 与 style 的 highlights；
   纯全览/氛围展示图若确实无需标注，可显式声明 "highlightRequired": false 放行
5. 同一场景内所有 highlights 必须严格互斥且落在所属场景时间区间内；全片标注样式必须全局统一
6. 严禁多场景视频全部使用单一全屏版式（full / full-speaker）
7. 本地引用素材存在性校验（voiceoverVideo、subtitleSrt、mediaPath、bgm.path、icons[].iconPath，可用 --skip-file-check 跳过）
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

RECOMMENDED_STYLES = {
    "popout-spotlight",
    "neon-glow-frame",
    "tab-glow-box",
}


def resolve_asset(base_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="渲染前强校验 storyboard.json（流程门禁/画幅/覆盖项/防漏标/防框体重叠/素材存在性）")
    parser.add_argument("--storyboard", default="storyboard.json", help="分镜 JSON 路径")
    parser.add_argument(
        "--stage",
        default="preview",
        choices=["preview", "final"],
        help="校验阶段：preview=第 3 步 10 秒样片前校验（默认）；final=第 4 步全片渲染前校验（强制拦截未完成字幕确认与 10 秒预览选型的偷跑）",
    )
    parser.add_argument("--skip-file-check", action="store_true", help="跳过本地素材文件存在性检查（仅用于草稿阶段）")
    args = parser.parse_args()

    path = Path(args.storyboard).resolve()
    if not path.exists():
        print(json.dumps({"ok": False, "errors": [f"找不到分镜文件：{path}"], "warnings": []}, ensure_ascii=False, indent=2))
        sys.exit(1)

    base_dir = path.parent
    data: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    errors: List[str] = []
    warnings: List[str] = []

    # 0. 第 4 步全片渲染前的物理流程门禁（防跳过字幕确认与 10 秒预览偷跑）
    if args.stage == "final":
        confirmed = data.get("userConfirmed") or {}
        if confirmed.get("subtitleConfirmed") is not True:
            errors.append(
                "流程门禁拦截：未检测到第 2 步字幕确认标记（storyboard.json 中 userConfirmed.subtitleConfirmed 必须为 true），严禁跳过字幕确认直接渲染全片！"
            )
        selection_file = base_dir / "preview_selection.json"
        preview_html = base_dir / "风格与字幕预览.html"
        has_preview_confirm = selection_file.exists() or (confirmed.get("previewConfirmed") is True)
        if not has_preview_confirm:
            errors.append(
                "流程门禁拦截：未检测到第 3 步 10 秒样片选型确认（缺少 preview_selection.json 且 userConfirmed.previewConfirmed 不为 true），严禁跳过 10 秒预览直接渲染全片！"
            )
        if not args.skip_file_check and not preview_html.exists():
            errors.append(
                "流程门禁拦截：当前目录未找到 风格与字幕预览.html，必须先完成第 3 步前 10 秒交互式预览选型！"
            )
        theme_obj = data.get("theme") or {}
        if not str(theme_obj.get("selectedThemeId", "") or "").strip():
            errors.append("流程门禁拦截：theme.selectedThemeId 为空，尚未锁定用户选定的视觉风格。")
        if not str(theme_obj.get("selectedSubtitleStyleId", "") or "").strip():
            errors.append("流程门禁拦截：theme.selectedSubtitleStyleId 为空，尚未锁定用户选定的字幕样式。")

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
    prev_scene_end = 0.0

    for s_idx, sc in enumerate(scenes):
        sid = sc.get("id", f"scene-{s_idx+1:02d}")
        vtype = str(sc.get("visualType", "")).lower()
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

        # 素材与图标存在性
        if not args.skip_file_check:
            media_path = str(sc.get("mediaPath", "") or "").strip()
            if media_path and not resolve_asset(base_dir, media_path).exists():
                errors.append(f"场景 [{sid}] mediaPath 文件不存在：{media_path}")
            for icon in sc.get("icons", []) or []:
                ip = str(icon.get("iconPath", "") or "").strip()
                if ip and not resolve_asset(base_dir, ip).exists():
                    errors.append(f"场景 [{sid}] 图标文件不存在：{ip}")

        # 画面本体标注检查（允许显式声明 highlightRequired: false 放行纯氛围/全览图）
        highlights = sc.get("highlights", []) or []
        highlight_required = sc.get("highlightRequired")
        is_media_demo = (
            any(k in vtype for k in ("screen", "evidence", "demo", "ui"))
            or layout == "evidence-focus"
        )
        if is_media_demo and highlight_required is not False and not highlights:
            errors.append(
                f"场景 [{sid}] 为录屏/截图展示（visualType={vtype}, layout={layout}），但 highlights 为空！"
                "请先运行 scripts/locate_frames.py 定位坐标并添加标注；若该图确为纯氛围全览无需标注，请显式设置 highlightRequired: false。"
            )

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
                    f"场景 [{sid}] highlight #{idx+1} 缺少 style 描述（可使用推荐样式 {sorted(RECOMMENDED_STYLES)} 或参考/原创标注样式名）。"
                )
            else:
                used_styles.add(style.strip())

            for k in ("x", "y", "w", "h"):
                val = box.get(k)
                if not isinstance(val, (int, float)) or val < 0 or val > 100:
                    errors.append(f"场景 [{sid}] highlight #{idx+1} 缺少有效百分比坐标 box.{k} (0-100)。")

    if len(used_styles) > 1:
        errors.append(
            f"全片混用了多种画面标注样式 {sorted(used_styles)}！整支视频必须全局统一只使用同一种标注样式。"
        )

    if len(scenes) >= 3 and layouts and layouts.issubset({"full", "full-speaker"}):
        errors.append(f"所有场景全部为全屏单一版式 {sorted(layouts)}，违反多版式窗口化原则。")

    ok = len(errors) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "scenes_checked": len(scenes),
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
