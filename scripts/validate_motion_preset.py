#!/usr/bin/env python3
"""
阶段 3B 沉淀后硬卡点校验脚本：validate_motion_preset.py
设计原则：
  绝不写死任何具体视觉风格、动效名或版式名（支持任意题材自由沉淀：用啥沉啥）。
  仅校验“下次拿来就能 1:1 复刻且开箱可编译”的通用工程底线：
  1. 目录与核心清单：motion-preset.json、ref-subtitle.json、preview-frames/（>=2 张基准截图）、components/index.ts；
  2. 动态 catalog 校验：登记的每个组件文件必须存在，且 exportName 确实在组件文件及 components/index.ts 中导出；
     至少覆盖 theme/shell 与 subtitle 两个通用基础类别（其余 motion/media-frame/layout/transition/highlight/pip 按本片实际自由登记）；
  3. 资产自包含校验：声明的本地字体（assets/fonts/）、BGM（assets/bgm/）及自定义 SFX 文件必须真实存在；
  4. 断链与硬编码扫描：拦截 ../styles/、../subtitles.json、../storyboard.json、本机绝对路径（C:\\ / /Users/）等导致下次报错的死依赖；
  5. 独立 TypeScript 编译校验：若检测到 tsc（或通过 --node-modules 指定），在临时沙箱内执行 tsc --noEmit 确保 components/ 零语法与类型错误。
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_CATALOG_KINDS = {
    "tokens",
    "shell",
    "subtitle",
    "pip",
    "highlight",
    "media-frame",
    "motion",
    "layout",
    "transition",
    "other",
}

BROKEN_IMPORT_PATTERNS = [
    (re.compile(r"""from\s+['"]\.\./(?:styles|scenes|components)/"""), "包含指向原项目外部目录的断链相对导入（../styles|scenes|components/）"),
    (re.compile(r"""from\s+['"]\.\.?/subtitles\.json['"]"""), "直接硬编码导入了具体视频的 subtitles.json（应改为通过 Props 传入）"),
    (re.compile(r"""from\s+['"]\.\.?/storyboard\.json['"]"""), "直接硬编码导入了具体视频的 storyboard.json（应改为通过 Props 传入）"),
    (re.compile(r"""['"][A-Za-z]:\\[^'"]+['"]"""), "包含 Windows 本机绝对路径硬编码"),
    (re.compile(r"""['"]/(?:Users|home)/[^'"]+['"]"""), "包含 macOS/Linux 本机绝对路径硬编码"),
]


def resolve_rel(base_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def _resolve_reexport_target(base_file: Path, spec: str) -> Optional[Path]:
    """解析相对路径导出目标（./Foo -> Foo.ts / Foo.tsx / Foo/index.ts / Foo/index.tsx）。"""
    if not spec.startswith("."):
        return None
    raw = (base_file.parent / spec).resolve()
    candidates = [
        raw,
        raw.with_suffix(".ts"),
        raw.with_suffix(".tsx"),
        raw / "index.ts",
        raw / "index.tsx",
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def check_export_in_file(file_path: Path, export_name: str, _visited: Optional[set] = None) -> bool:
    """检查文件是否真正导出了指定符号（支持直接导出、export { ... } 以及递归追踪 export * from）。"""
    visited = _visited if _visited is not None else set()
    resolved = file_path.resolve()
    if resolved in visited or not resolved.exists():
        return False
    visited.add(resolved)

    text = resolved.read_text(encoding="utf-8", errors="replace")
    esc = re.escape(export_name)
    direct_patterns = [
        rf"\bexport\s+(?:declare\s+)?(?:const|let|var|function|class|type|interface|enum)\s+{esc}\b",
        rf"\bexport\s*\{{[^}}]*\b(?:as\s+)?{esc}\b[^}}]*\}}",
    ]
    if any(re.search(pat, text) for pat in direct_patterns):
        return True

    # 递归追踪 export * from './xxx'，避免任意 wildcard 导出绕过符号校验
    for m in re.finditer(r"""\bexport\s+\*\s+from\s+['"]([^'"]+)['"]""", text):
        target = _resolve_reexport_target(resolved, m.group(1))
        if target and check_export_in_file(target, export_name, visited):
            return True
    return False


def find_tsc(node_modules_arg: str, preset_dir: Path) -> Optional[Path]:
    candidates: List[Path] = []
    if node_modules_arg:
        nm = Path(node_modules_arg).resolve()
        candidates += [nm / ".bin" / "tsc.cmd", nm / ".bin" / "tsc"]
    # 尝试当前工作目录旁边的 .remotion-work/node_modules
    for parent in [preset_dir.parent, Path.cwd()]:
        nm = parent / ".remotion-work" / "node_modules"
        candidates += [nm / ".bin" / "tsc.cmd", nm / ".bin" / "tsc"]
    for c in candidates:
        if c.exists():
            return c
    which_tsc = shutil.which("tsc")
    return Path(which_tsc) if which_tsc else None


def run_ts_compile_check(preset_dir: Path, tsc_path: Path, node_modules_dir: Optional[Path]) -> Optional[str]:
    """在系统临时目录中对 preset/components 做零污染独立 tsc --noEmit 校验。"""
    comp_dir = preset_dir / "components"
    if not comp_dir.exists():
        return "缺少 components/ 目录，无法执行 TypeScript 编译检查。"

    tmp_dir = Path(tempfile.mkdtemp(prefix="preset_tsc_"))
    try:
        shutil.copytree(comp_dir, tmp_dir / "src")
        tsconfig = {
            "compilerOptions": {
                "target": "ES2022",
                "module": "ESNext",
                "moduleResolution": "bundler",
                "jsx": "react-jsx",
                "strict": False,
                "noEmit": True,
                "esModuleInterop": True,
                "skipLibCheck": True,
                "resolveJsonModule": True,
            },
            "include": ["src"],
        }
        (tmp_dir / "tsconfig.json").write_text(json.dumps(tsconfig, indent=2), encoding="utf-8")

        nm_link = tmp_dir / "node_modules"
        if node_modules_dir and node_modules_dir.exists():
            if sys.platform == "win32":
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(nm_link), str(node_modules_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                nm_link.symlink_to(node_modules_dir, target_is_directory=True)

        proc = subprocess.run(
            [str(tsc_path), "-p", str(tmp_dir / "tsconfig.json"), "--noEmit"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode != 0:
            lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
            return " ; ".join(lines[:6]) or "tsc 编译失败"
        return None
    finally:
        nm_link = tmp_dir / "node_modules"
        if nm_link.exists() or nm_link.is_symlink():
            if sys.platform == "win32":
                subprocess.run(["cmd", "/c", "rmdir", str(nm_link)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                nm_link.unlink(missing_ok=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="校验 motion-preset 风格沉淀包完整性与独立可复用性（零风格写死）")
    parser.add_argument("--preset-dir", default="motion-preset", help="预设包目录路径（默认 motion-preset）")
    parser.add_argument("--node-modules", default="", help="可选：用于独立 tsc 编译校验的 node_modules 路径")
    parser.add_argument("--skip-tsc", action="store_true", help="跳过 TypeScript 编译检查")
    args = parser.parse_args()

    preset_dir = Path(args.preset_dir).resolve()
    errors: List[str] = []
    warnings: List[str] = []

    if not preset_dir.exists() or not preset_dir.is_dir():
        print(json.dumps({"ok": False, "errors": [f"找不到预设包目录：{preset_dir}"], "warnings": []}, ensure_ascii=False, indent=2))
        sys.exit(1)

    # 1. 校验 motion-preset.json
    manifest_path = preset_dir / "motion-preset.json"
    manifest: Dict[str, Any] = {}
    if not manifest_path.exists():
        errors.append("缺少核心清单文件：motion-preset.json")
    else:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"motion-preset.json 解析失败：{exc}")

    for req_key in ("schemaVersion", "meta", "theme", "typography", "subtitle", "motion", "audio"):
        if manifest and req_key not in manifest:
            errors.append(f"motion-preset.json 缺少必需字段：{req_key}")

    # 2. 校验 ref-subtitle.json（供阶段 3A 预览页直连）
    ref_sub_path = preset_dir / "ref-subtitle.json"
    if not ref_sub_path.exists():
        errors.append("缺少 ref-subtitle.json（阶段 3A 预览页 --motion-preset 需要据此 1:1 复刻字幕样式）")
    else:
        try:
            ref_sub = json.loads(ref_sub_path.read_text(encoding="utf-8"))
            for k in ("id", "name", "css"):
                if not str(ref_sub.get(k, "") or "").strip():
                    errors.append(f"ref-subtitle.json 缺少非空字段：{k}")
        except Exception as exc:
            errors.append(f"ref-subtitle.json 解析失败：{exc}")

    # 3. 校验 preview-frames/ 视觉基准截图
    frames_dir = preset_dir / "preview-frames"
    frame_files: List[Path] = []
    if not frames_dir.exists() or not frames_dir.is_dir():
        errors.append("缺少 preview-frames/ 视觉基准截图目录（下次复刻需据此核对留白、光影与视觉重心）")
    else:
        frame_files = sorted(
            p for p in frames_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS
        )
        if len(frame_files) < 2:
            errors.append(f"preview-frames/ 中有效成片基准截图不足 2 张（当前 {len(frame_files)} 张），请至少保留开场与核心场景截图。")

    # 4. 校验动态 catalog（不限定任何写死组件/风格，只核对本片登记的组件均真实存在并正确导出）
    comp_dir = preset_dir / "components"
    index_file = comp_dir / "index.ts"
    if not comp_dir.exists() or not comp_dir.is_dir():
        errors.append("缺少 components/ 参数化组件目录。")
    elif not index_file.exists():
        errors.append("缺少统一导出入口文件：components/index.ts")

    catalog = manifest.get("catalog")
    registered_kinds = set()
    if not isinstance(catalog, list) or len(catalog) == 0:
        errors.append(
            "motion-preset.json 缺少非空 catalog 组件动态登记列表（需如实登记本片实际抽离沉淀的壳子、字幕、载体、动效与版式组件）。"
        )
    else:
        for idx, entry in enumerate(catalog, start=1):
            if not isinstance(entry, dict):
                errors.append(f"catalog[{idx}] 必须是对象。")
                continue
            exp_name = str(entry.get("exportName", "") or "").strip()
            rel_file = str(entry.get("file", "") or "").strip()
            kind = str(entry.get("kind", "") or "").strip()
            if not exp_name or not rel_file:
                errors.append(f"catalog[{idx}] 缺少 exportName 或 file。")
                continue
            if kind:
                registered_kinds.add(kind)
                if kind not in ALLOWED_CATALOG_KINDS:
                    warnings.append(f"catalog[{idx}] 的 kind='{kind}' 不在建议分类 {sorted(ALLOWED_CATALOG_KINDS)} 中。")

            target_file = resolve_rel(preset_dir, rel_file)
            if not target_file.exists():
                errors.append(f"catalog 登记的组件文件不存在：{rel_file}（exportName={exp_name}）")
            else:
                if not check_export_in_file(target_file, exp_name):
                    errors.append(f"组件文件 {rel_file} 中未导出声明的符号：{exp_name}")
            if index_file.exists() and not check_export_in_file(index_file, exp_name):
                errors.append(f"统一入口 components/index.ts 未导出 catalog 中的符号：{exp_name}")

        if "shell" not in registered_kinds:
            errors.append("catalog 中至少应登记 1 个 kind='shell' 的背景/主题壳组件。")
        if "subtitle" not in registered_kinds:
            errors.append("catalog 中至少应登记 1 个 kind='subtitle' 的参数化字幕组件。")
        if not (registered_kinds & {"motion", "layout", "media-frame", "transition"}):
            warnings.append(
                "catalog 中未登记任何 motion / layout / media-frame / transition 组件——若只沉了外壳，下次将无法 1:1 复刻本片核心视觉与动效！"
            )

    # 5. 扫描 components/ 中的断链导入与本地绝对路径硬编码
    ts_files: List[Path] = []
    if comp_dir.exists():
        ts_files = sorted(list(comp_dir.rglob("*.ts")) + list(comp_dir.rglob("*.tsx")))
        for tf in ts_files:
            content = tf.read_text(encoding="utf-8", errors="replace")
            rel_tf = tf.relative_to(preset_dir).as_posix()
            for pat, reason in BROKEN_IMPORT_PATTERNS:
                if pat.search(content):
                    errors.append(f"{rel_tf}：{reason}")
            # 提醒是否混杂了多套未提纯的落选候选风格分支
            hit_styles = [tag for tag in ("'style-1'", "'style-2'", "'style-3'") if tag in content]
            if len(hit_styles) >= 2:
                warnings.append(
                    f"{rel_tf} 疑似保留了多套候选风格分支（{', '.join(hit_styles)}），建议仅提纯最终拍板的那 1 套纯净风格。"
                )

    # 6. 校验声明的实体音频与字体资产
    audio_cfg = manifest.get("audio") or {}
    bgm_cfg = audio_cfg.get("bgm") or {}
    if bgm_cfg.get("enabled"):
        bgm_rel = str(bgm_cfg.get("path", "") or "").strip()
        if not bgm_rel:
            errors.append("audio.bgm.enabled 为 true，但 audio.bgm.path 为空。")
        elif not resolve_rel(preset_dir, bgm_rel).exists():
            errors.append(f"声明的 BGM 实体文件不存在于预设包内：{bgm_rel}")

    sfx_cfg = audio_cfg.get("sfx") or {}
    if sfx_cfg.get("enabled") and not sfx_cfg.get("package"):
        # 未使用 @remotion/sfx 等 npm 包时，检查自定义本地音效文件
        mapping = sfx_cfg.get("mapping") or {}
        for k, v in mapping.items():
            sv = str(v or "").strip()
            if sv and ("/" in sv or "\\" in sv or "." in sv):
                if not resolve_rel(preset_dir, sv).exists():
                    errors.append(f"自定义 SFX 实体文件不存在（{k}）：{sv}")

    typo_cfg = manifest.get("typography") or {}
    for f_entry in typo_cfg.get("bundledFonts", []) or []:
        f_rel = str(f_entry.get("file", "") if isinstance(f_entry, dict) else f_entry).strip()
        if f_rel and not resolve_rel(preset_dir, f_rel).exists():
            errors.append(f"声明打包的自定义字体文件不存在：{f_rel}")

    # 7. 可选独立 TypeScript 编译验证
    tsc_status = "skipped"
    if not args.skip_tsc and ts_files:
        tsc_path = find_tsc(args.node_modules, preset_dir)
        nm_dir: Optional[Path] = None
        if args.node_modules:
            nm_dir = Path(args.node_modules).resolve()
        elif tsc_path and tsc_path.parent.name == ".bin":
            nm_dir = tsc_path.parent.parent

        if tsc_path and nm_dir and nm_dir.exists():
            tsc_err = run_ts_compile_check(preset_dir, tsc_path, nm_dir)
            if tsc_err:
                tsc_status = "failed"
                errors.append(f"components/ 独立 TypeScript 编译未通过：{tsc_err}")
            else:
                tsc_status = "passed"
        else:
            tsc_status = "not_available"
            warnings.append("未找到带 Remotion 依赖的 node_modules/tsc，已跳过独立 TS 编译检查（可通过 --node-modules 指定）。")

    ok = len(errors) == 0
    print(
        json.dumps(
            {
                "ok": ok,
                "preset_dir": str(preset_dir),
                "catalog_count": len(catalog) if isinstance(catalog, list) else 0,
                "catalog_kinds": sorted(registered_kinds),
                "preview_frames_count": len(frame_files),
                "ts_files_count": len(ts_files),
                "tsc_check": tsc_status,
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
