#!/usr/bin/env python3
"""
阶段 3 渲染前硬卡点校验脚本
校验项：
1. 凡包含本地录屏/截图的场景（evidence-window / screen-recording 或 mediaPath 指向本地素材且需展示细节），
   必须包含至少 1 条带有效 {x, y, w, h} 与 style 的画面本体标注（highlights），严禁偷懒漏标！
2. 同一场景内所有 highlights 必须严格互斥：highlights[i].startSec >= highlights[i-1].endSec。
3. 严禁整部视频全部场景都是单一 full 版式。
"""

import argparse
import json
import sys
from pathlib import Path
from typing import List

VALID_STYLES = {
    "hand-drawn-circle",
    "pill-capsule",
    "spotlight-dim",
    "highlighter-sweep",
    "magnifier-pop",
}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="渲染前强校验 storyboard.json（防漏标、防框体叠加）")
    parser.add_argument("--storyboard", default="storyboard.json", help="分镜 JSON 路径")
    args = parser.parse_args()

    path = Path(args.storyboard).resolve()
    if not path.exists():
        print(json.dumps({"ok": False, "errors": [f"找不到分镜文件：{path}"]}, ensure_ascii=False, indent=2))
        sys.exit(1)

    data = json.loads(path.read_text(encoding="utf-8"))
    scenes = data.get("scenes", [])
    errors: List[str] = []

    if not scenes:
        errors.append("scenes 列表为空。")

    layouts = set()
    for sc in scenes:
        sid = sc.get("id", "unknown")
        vtype = str(sc.get("visualType", "")).lower()
        layout = str(sc.get("layout", "")).lower()
        if layout:
            layouts.add(layout)

        highlights = sc.get("highlights", [])
        is_media_demo = (
            any(k in vtype for k in ("screen", "evidence", "demo", "ui"))
            or layout == "evidence-focus"
        )
        if is_media_demo and not highlights:
            errors.append(
                f"场景 [{sid}] 为录屏/截图展示（visualType={vtype}, layout={layout}），但 highlights 为空！"
                "必须先运行 scripts/locate_frames.py 定位目标百分比坐标并添加画面本体标注。"
            )

        prev_end = -1.0
        for idx, hl in enumerate(highlights):
            s = float(hl.get("startSec", -1))
            e = float(hl.get("endSec", -1))
            style = hl.get("style", "")
            box = hl.get("box", {})

            if e <= s:
                errors.append(f"场景 [{sid}] highlight #{idx+1} 时间无效：startSec={s}, endSec={e}。")
            if prev_end > 0 and s < prev_end - 1e-6:
                errors.append(
                    f"场景 [{sid}] highlight #{idx+1} (start={s}) 与前一个标注 (end={prev_end}) 时间重叠，违反框体互斥原则！"
                )
            prev_end = max(prev_end, e)

            if style not in VALID_STYLES:
                errors.append(
                    f"场景 [{sid}] highlight #{idx+1} style='{style}' 无效，必须是 {sorted(VALID_STYLES)} 之一。"
                )

            for k in ("x", "y", "w", "h"):
                val = box.get(k)
                if not isinstance(val, (int, float)) or val < 0 or val > 100:
                    errors.append(f"场景 [{sid}] highlight #{idx+1} 缺少有效百分比坐标 box.{k} (0-100)。")

    if len(scenes) >= 3 and layouts == {"full"}:
        errors.append("所有场景全部为 full 版式，违反多版式窗口化原则。")

    ok = len(errors) == 0
    print(json.dumps({"ok": ok, "scenes_checked": len(scenes), "errors": errors}, ensure_ascii=False, indent=2))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
