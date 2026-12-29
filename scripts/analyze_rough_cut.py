#!/usr/bin/env python3
"""
第 1 步：口播精剪辅助分析、方案预检与成片复检脚本（零第三方依赖）

核心能力：
1. prepare       将 Whisper 词级时间戳 JSON 压缩为紧凑结构化审阅稿，自动标记疑似重复句、
                 句内重启/结巴、长停顿；若有参考口播稿（可选），自动逐句对齐并标出重录与偏离段落。
2. verify-plan   在运行 rough_cut.py 前校验 keep_segments.json：检查切点是否拦腰截断词边界、
                 模拟保留文本是否仍残留重复句/拼接重复，并提示极短切除区间供二次确认。
3. verify-output 对精剪成片执行剪后复检：可靠检测全片含片尾的残留超长静音，并按需导出轻量检查音频。
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PUNCT_RE = re.compile(r"[\s，。！？；：、,.!?;:…~“”\"'‘’（）()《》【】\[\]\-—·]+")
SENTENCE_END_RE = re.compile(r"[。！？.!?]$")
CLAUSE_END_RE = re.compile(r"[，。！？；,.!?;]$")

# 自动扫描口播稿时排除的常见工程/产物文件
EXCLUDED_SCRIPT_NAMES = {
    "skill.md",
    "readme.md",
    "license",
    "license.md",
    "changelog.md",
    "剪辑分镜表.md",
    "参考视频风格分析.md",
}


def normalize_text(text: str) -> str:
    """去除标点与空白并转小写，用于通用相似度与重复检测。"""
    return PUNCT_RE.sub("", text).lower()


def format_ts(sec: float) -> str:
    sec = max(0.0, float(sec))
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m:02d}:{s:05.2f}"


def load_words(words_json_path: Path) -> List[Dict[str, Any]]:
    """展平 extract_srt.py 输出的 raw_words.json 为按时间排序的词级列表。"""
    data = json.loads(words_json_path.read_text(encoding="utf-8"))
    words: List[Dict[str, Any]] = []
    for seg in data:
        seg_words = seg.get("words") or []
        if seg_words:
            for w in seg_words:
                txt = str(w.get("word", ""))
                if not txt.strip():
                    continue
                s = float(w.get("start", 0.0))
                e = float(w.get("end", s))
                if e < s:
                    e = s
                words.append({"start": round(s, 3), "end": round(e, 3), "word": txt})
        else:
            txt = str(seg.get("text", "")).strip()
            if txt:
                s = float(seg.get("start", 0.0))
                e = float(seg.get("end", s))
                words.append({"start": round(s, 3), "end": round(e, 3), "word": txt})
    words.sort(key=lambda x: (x["start"], x["end"]))
    return words


def build_chunks(
    words: List[Dict[str, Any]],
    pause_threshold: float = 0.35,
    max_chunk_chars: int = 38,
) -> List[Dict[str, Any]]:
    """按真实词间停顿与句末标点将词流切分为自然语块。"""
    if not words:
        return []

    chunks: List[Dict[str, Any]] = []
    cur: List[Dict[str, Any]] = []
    cur_len = 0

    def flush() -> None:
        nonlocal cur, cur_len
        if not cur:
            return
        text = "".join(w["word"] for w in cur).strip()
        if text:
            chunks.append(
                {
                    "id": len(chunks) + 1,
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "text": text,
                    "norm": normalize_text(text),
                    "words": cur,
                }
            )
        cur = []
        cur_len = 0

    for w in words:
        piece = w["word"]
        if cur:
            gap = w["start"] - cur[-1]["end"]
            prev_text = cur[-1]["word"].strip()
            if gap >= pause_threshold:
                flush()
            elif SENTENCE_END_RE.search(prev_text) and cur_len >= 6:
                flush()
            elif CLAUSE_END_RE.search(prev_text) and cur_len >= max_chunk_chars:
                flush()
        cur.append(w)
        cur_len += len(piece.strip())

    flush()

    for idx, ch in enumerate(chunks):
        if idx == 0:
            ch["gap_before"] = round(ch["start"], 3)
        else:
            ch["gap_before"] = round(max(0.0, ch["start"] - chunks[idx - 1]["end"]), 3)
    return chunks


def common_prefix_len(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def detect_intra_stutter(chunk: Dict[str, Any]) -> List[str]:
    """
    通用句内重复/结巴/重启检测：
    1. 去标点文本中出现连续重复的 2~8 字子串（短语复读）或同一单字连续出现 3 次及以上（如“我我我觉得”）；
    2. 相邻词间存在短停顿（>=0.12s）且后词与前词同字首重启，或停顿后重复同一词。
    """
    notes: List[str] = []
    norm = chunk["norm"]

    # 1a. 连续重复的 2~8 字子串
    seen_spans: List[str] = []
    for k in range(min(8, len(norm) // 2), 1, -1):
        for i in range(0, len(norm) - 2 * k + 1):
            sub = norm[i : i + k]
            if sub == norm[i + k : i + 2 * k]:
                if not any(sub in s for s in seen_spans):
                    seen_spans.append(sub)
                    notes.append(f"句内连续重复片段「{sub}」（长度 {k} 字）")
                break
        if len(notes) >= 2:
            break

    # 1b. 单字 3 连结巴（如“那那那个”、“我我我觉得”，排除纯数字如 000 / 999）
    m_triple = re.search(r"([^\d\W])\1\1", norm)
    if m_triple and len(notes) < 2:
        notes.append(f"句内单字连读结巴「{m_triple.group(0)}」")

    # 2. 基于词级停顿的短促重启检测
    words = chunk["words"]
    for i in range(1, len(words)):
        prev_w = normalize_text(words[i - 1]["word"])
        curr_w = normalize_text(words[i]["word"])
        gap = words[i]["start"] - words[i - 1]["end"]
        if not prev_w or not curr_w:
            continue
        if gap >= 0.12 and prev_w[0] == curr_w[0] and (len(prev_w) <= 3 or common_prefix_len(prev_w, curr_w) >= 2):
            notes.append(
                f"词间停顿 {gap:.2f}s 后疑似重启（{words[i-1]['start']:.2f}s → {words[i]['start']:.2f}s）"
            )
            break
        if gap >= 0.18 and prev_w == curr_w:
            notes.append(
                f"停顿 {gap:.2f}s 后重复词（{words[i-1]['start']:.2f}s → {words[i]['start']:.2f}s）"
            )
            break

    return notes


def detect_chunk_issues(
    chunks: List[Dict[str, Any]],
    long_pause_sec: float = 0.60,
) -> Dict[int, List[str]]:
    """对全部语块执行通用问题标记（重复句、重录前缀、句内重启、长停顿）。"""
    issues: Dict[int, List[str]] = {}

    def add_issue(chunk_id: int, msg: str) -> None:
        issues.setdefault(chunk_id, []).append(msg)

    for idx, ch in enumerate(chunks):
        cid = ch["id"]
        if idx > 0 and ch["gap_before"] >= long_pause_sec:
            add_issue(cid, f"前有长停顿 {ch['gap_before']:.2f}s")

        for note in detect_intra_stutter(ch):
            add_issue(cid, note)

        norm_cur = ch["norm"]
        if len(norm_cur) < 2:
            continue

        # 与前 1~2 个语块比较，捕捉整句重录或说一半重来
        for back in (1, 2):
            if idx - back < 0:
                continue
            prev = chunks[idx - back]
            norm_prev = prev["norm"]
            if len(norm_prev) < 2:
                continue

            ratio = difflib.SequenceMatcher(None, norm_prev, norm_cur).ratio()
            pref = common_prefix_len(norm_prev, norm_cur)
            shorter = min(len(norm_prev), len(norm_cur))

            if ratio >= 0.58 and shorter >= 3:
                add_issue(
                    prev["id"],
                    f"疑似被 #{cid} 重录替代（相似度 {ratio:.0%}，建议核查是否删除前遍）",
                )
                break
            # 召回优先：宁可多提示让人工裁决，也不能漏掉说一半重录
            if pref >= 3 and len(norm_prev) <= len(norm_cur) + 2:
                add_issue(
                    prev["id"],
                    f"与 #{cid} 前 {pref} 字重合（疑似说一半重录，建议核查是否删除前遍）",
                )
                break
            if len(norm_prev) >= 3 and norm_prev in norm_cur:
                add_issue(
                    prev["id"],
                    f"全文包含于 #{cid} 中（疑似前遍半句/重复，建议核查是否删除）",
                )
                break

    return issues


def auto_discover_script(search_dir: Path) -> Optional[Path]:
    """
    自动扫描当前目录是否有参考口播稿（可选，不强求）。
    优先匹配文件名含口播/文案/脚本/逐字稿/script 的 .md/.txt，其次考虑唯一的小型中文文本稿。
    """
    if not search_dir.exists():
        return None

    keywords = ("口播", "文案", "脚本", "逐字稿", "文稿", "台词", "script", "copy")
    candidates: List[Tuple[int, Path]] = []

    for p in sorted(search_dir.iterdir()):
        if not p.is_file():
            continue
        if p.name.startswith("."):
            continue
        if p.suffix.lower() not in (".md", ".txt"):
            continue
        if p.name.lower() in EXCLUDED_SCRIPT_NAMES:
            continue
        try:
            size = p.stat().st_size
            if size < 20 or size > 200_000:
                continue
        except OSError:
            continue
        lower_name = p.name.lower()
        score = 2 if any(k in lower_name for k in keywords) else 1
        candidates.append((score, p))

    if not candidates:
        return None
    candidates.sort(key=lambda x: (-x[0], x[1].name))
    if candidates[0][0] >= 2:
        return candidates[0][1]
    if len(candidates) == 1:
        return candidates[0][1]
    return None


def split_reference_script(script_text: str) -> List[Dict[str, Any]]:
    """将参考口播稿切分为带编号的参考句列表。"""
    lines = [ln.strip() for ln in script_text.splitlines() if ln.strip()]
    sentences: List[Dict[str, Any]] = []
    for ln in lines:
        if re.match(r"^[-=*_]{3,}$", ln):
            continue
        cleaned = re.sub(r"^#+\s*", "", ln).strip()
        parts = [p.strip() for p in re.split(r"(?<=[。！？!?])", cleaned) if p.strip()]
        for p in parts:
            norm = normalize_text(p)
            if len(norm) >= 2:
                sentences.append({"id": len(sentences) + 1, "text": p, "norm": norm})
    return sentences


def align_chunks_to_script(
    chunks: List[Dict[str, Any]],
    ref_sentences: List[Dict[str, Any]],
) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, List[str]]]:
    """
    将转写语块与参考口播稿做轻量滑动窗口对齐（保持单调趋势同时容忍重录回退）。
    返回：(chunk_id -> 匹配信息, chunk_id -> 额外告警列表)
    """
    alignments: Dict[int, Dict[str, Any]] = {}
    extra_issues: Dict[int, List[str]] = {}
    if not chunks or not ref_sentences:
        return alignments, extra_issues

    cursor = 0
    ref_hits: Dict[int, List[int]] = {}

    for ch in chunks:
        norm_c = ch["norm"]
        if len(norm_c) < 2:
            continue

        win_start = max(0, cursor - 2)
        win_end = min(len(ref_sentences), cursor + 7)
        best_idx = -1
        best_score = 0.0

        for r_idx in range(win_start, win_end):
            ref_n = ref_sentences[r_idx]["norm"]
            sm = difflib.SequenceMatcher(None, norm_c, ref_n)
            full_ratio = sm.ratio()
            matched_chars = sum(b.size for b in sm.get_matching_blocks())
            contain_ratio = matched_chars / max(1, len(norm_c))
            score = max(full_ratio, contain_ratio * 0.92)
            if score > best_score:
                best_score = score
                best_idx = r_idx

        if best_idx >= 0 and best_score >= 0.38:
            ref_id = ref_sentences[best_idx]["id"]
            alignments[ch["id"]] = {
                "ref_id": ref_id,
                "score": round(best_score, 2),
                "ref_text": ref_sentences[best_idx]["text"],
            }
            ref_hits.setdefault(ref_id, []).append(ch["id"])
            if best_idx >= cursor:
                cursor = best_idx
        else:
            alignments[ch["id"]] = {"ref_id": None, "score": round(best_score, 2), "ref_text": ""}
            if len(norm_c) >= 3:
                extra_issues.setdefault(ch["id"], []).append(
                    f"与参考口播稿匹配度偏低（{best_score:.0%}），请核查是否为口误/废句或有效临场补充"
                )

    chunk_by_id = {c["id"]: c for c in chunks}
    for ref_id, cids in ref_hits.items():
        if len(cids) < 2:
            continue
        for i in range(len(cids) - 1):
            c1 = chunk_by_id[cids[i]]
            c2 = chunk_by_id[cids[i + 1]]
            overlap = difflib.SequenceMatcher(None, c1["norm"], c2["norm"]).ratio()
            if overlap >= 0.40:
                extra_issues.setdefault(c1["id"], []).append(
                    f"与 #{c2['id']} 对应参考口播稿同一句 [S{ref_id:02d}] 且重合 {overlap:.0%}（疑似重录前遍）"
                )

    return alignments, extra_issues


def format_compact_words(words: List[Dict[str, Any]]) -> str:
    """将词级时间戳格式化为单行紧凑字符串，便于精确到毫秒定位切点。"""
    parts = [f"{w['word'].strip()}({w['start']:.2f}-{w['end']:.2f})" for w in words if w["word"].strip()]
    return " ".join(parts)


def cmd_prepare(args: argparse.Namespace) -> None:
    words_path = Path(args.words_json).resolve()
    if not words_path.exists():
        raise FileNotFoundError(f"找不到词级时间戳文件：{words_path}")

    words = load_words(words_path)
    chunks = build_chunks(words, pause_threshold=args.pause_threshold)
    issues = detect_chunk_issues(chunks, long_pause_sec=args.long_pause)

    script_path: Optional[Path] = None
    if args.script:
        if args.script.lower() == "auto":
            script_path = auto_discover_script(Path(args.workdir).resolve())
        else:
            cand = Path(args.script).resolve()
            if cand.exists():
                script_path = cand

    ref_sentences: List[Dict[str, Any]] = []
    alignments: Dict[int, Dict[str, Any]] = {}
    if script_path is not None:
        ref_text = script_path.read_text(encoding="utf-8", errors="replace")
        ref_sentences = split_reference_script(ref_text)
        alignments, script_issues = align_chunks_to_script(chunks, ref_sentences)
        for cid, msgs in script_issues.items():
            for m in msgs:
                if m not in issues.get(cid, []):
                    issues.setdefault(cid, []).append(m)

    total_dur = chunks[-1]["end"] if chunks else 0.0
    flagged_ids = sorted(issues.keys())

    md_lines: List[str] = [
        "# 口播精剪结构化审阅稿",
        "",
        f"- **词级来源**：`{words_path.name}`（共 {len(words)} 个词，总跨度 {total_dur:.2f}s）",
        f"- **自然语块数**：{len(chunks)} 段（停顿切分阈值 `{args.pause_threshold:.2f}s`）",
        f"- **参考口播稿**：{f'`{script_path.name}`（已解析 {len(ref_sentences)} 句并完成对照）' if script_path else '未提供（仅基于转写与停顿分析）'}",
        f"- **自动标出的疑似问题语块**：{len(flagged_ids)} 处（请逐项审阅裁决，同时通读全文避免漏网）",
        "",
    ]

    if flagged_ids:
        md_lines.append("## 疑似问题重点核查清单")
        md_lines.append("")
        md_lines.append("| 语块 | 时间段 (秒) | 转写内容 | 自动检测提示 |")
        md_lines.append("| :--- | :--- | :--- | :--- |")
        chunk_map = {c["id"]: c for c in chunks}
        for cid in flagged_ids:
            ch = chunk_map[cid]
            note_str = "；".join(issues[cid]).replace("|", "\\|")
            txt_str = ch["text"].replace("|", "\\|")
            md_lines.append(
                f"| `#{cid:02d}` | `{ch['start']:.2f} - {ch['end']:.2f}` | {txt_str} | {note_str} |"
            )
        md_lines.append("")

    if ref_sentences:
        md_lines.append("## 参考口播稿（逐句编号）")
        md_lines.append("")
        for rs in ref_sentences:
            md_lines.append(f"- `[S{rs['id']:02d}]` {rs['text']}")
        md_lines.append("")

    md_lines.append("## 逐语块审阅明细（含关键词级边界）")
    md_lines.append("")
    for ch in chunks:
        cid = ch["id"]
        flag_badge = " **[需核查]**" if cid in issues else ""
        ref_info = ""
        if cid in alignments and alignments[cid]["ref_id"] is not None:
            ref_info = f" | 对照 `[S{alignments[cid]['ref_id']:02d}]`({alignments[cid]['score']:.0%})"
        elif cid in alignments:
            ref_info = " | 对照 `无高匹配`"
        md_lines.append(
            f"### `#{cid:02d}` `{ch['start']:.2f}s - {ch['end']:.2f}s` ({format_ts(ch['start'])} - {format_ts(ch['end'])}) | 前停顿 `{ch['gap_before']:.2f}s`{ref_info}{flag_badge}"
        )
        md_lines.append(f"- 文本：{ch['text']}")
        if cid in issues:
            md_lines.append(f"- 提示：{'；'.join(issues[cid])}")
        if cid in issues or len(ch["words"]) >= 8:
            md_lines.append(f"- 词级：`{format_compact_words(ch['words'])}`")
        md_lines.append("")

    out_path = Path(args.output).resolve()
    out_path.write_text("\n".join(md_lines), encoding="utf-8")

    summary = {
        "review_file": str(out_path),
        "total_words": len(words),
        "chunk_count": len(chunks),
        "flagged_count": len(flagged_ids),
        "flagged_chunk_ids": flagged_ids,
        "reference_script": str(script_path) if script_path else None,
        "reference_sentence_count": len(ref_sentences),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_verify_plan(args: argparse.Namespace) -> None:
    words_path = Path(args.words_json).resolve()
    seg_path = Path(args.segments).resolve()
    if not words_path.exists():
        raise FileNotFoundError(f"找不到词级时间戳文件：{words_path}")
    if not seg_path.exists():
        raise FileNotFoundError(f"找不到保留区间文件：{seg_path}")

    words = load_words(words_path)
    raw_segments = json.loads(seg_path.read_text(encoding="utf-8"))

    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(raw_segments, list) or not raw_segments:
        errors.append("keep_segments.json 为空或格式不是数组。")

    # 1. 区间基础合法性校验（按时间顺序核对）
    prev_end = -1.0
    valid_segments: List[Tuple[int, float, float]] = []
    for idx, seg in enumerate(raw_segments):
        s = float(seg.get("start", -1))
        e = float(seg.get("end", -1))
        if e <= s:
            errors.append(f"第 {idx+1} 段区间非法：start={s:.2f} >= end={e:.2f}")
            continue
        if e - s < 0.15:
            warnings.append(f"第 {idx+1} 段过短（{e-s:.2f}s），可能产生碎音或爆音：{s:.2f}-{e:.2f}")
        if s < prev_end - 0.01:
            warnings.append(f"第 {idx+1} 段与前一段存在重叠：{s:.2f} < {prev_end:.2f}")
        prev_end = max(prev_end, e)
        valid_segments.append((idx + 1, s, e))

    # 2. 检查切点是否把单个词拦腰截断（吞字风险）以及相邻极短删段确认
    kept_chunks_sim: List[Dict[str, Any]] = []
    for idx, (seg_no, s, e) in enumerate(valid_segments):
        seg_words: List[Dict[str, Any]] = []
        for w in words:
            ws, we = w["start"], w["end"]
            if ws + 0.04 < s < we - 0.04:
                warnings.append(
                    f"第 {seg_no} 段起点 {s:.2f}s 落在词「{w['word'].strip()}」({ws:.2f}-{we:.2f}) 中间，存在吞字风险"
                )
            if ws + 0.04 < e < we - 0.04:
                warnings.append(
                    f"第 {seg_no} 段终点 {e:.2f}s 落在词「{w['word'].strip()}」({ws:.2f}-{we:.2f}) 中间，存在吞尾音风险"
                )
            mid = (ws + we) / 2.0
            if s - 0.03 <= mid <= e + 0.03:
                seg_words.append(w)

        seg_text = "".join(w["word"] for w in seg_words).strip()
        if seg_text:
            kept_chunks_sim.append(
                {
                    "id": seg_no,
                    "start": s,
                    "end": e,
                    "text": seg_text,
                    "norm": normalize_text(seg_text),
                    "words": seg_words,
                    "gap_before": 0.0,
                }
            )

        # 检查两段之间极短切除间隔里是否正好夹着词（供确认是否刻意切除，rough_cut 已保护不会吞并）
        if idx > 0:
            _, prev_s, prev_e_cur = valid_segments[idx - 1]
            cut_gap = s - prev_e_cur
            if 0.02 < cut_gap < 0.22:
                cut_words = [
                    w["word"].strip()
                    for w in words
                    if prev_e_cur - 0.01 <= (w["start"] + w["end"]) / 2.0 <= s + 0.01
                ]
                if not cut_words:
                    warnings.append(
                        f"第 {idx} 段与第 {seg_no} 段之间存在无词极短空隙（{cut_gap:.2f}s），若无需切开可合并为一段以减少拼接点"
                    )

    # 3. 检查模拟保留后的文本中是否仍残留重复句或句内重启
    residual_issues = detect_chunk_issues(kept_chunks_sim, long_pause_sec=999.0)
    for cid, msgs in residual_issues.items():
        for m in msgs:
            warnings.append(f"保留段 #{cid:02d} 仍疑似残留问题：{m}")

    # 4. 检查相邻保留段拼接处是否直接把两个高度重复的段拼在了一起
    for i in range(len(kept_chunks_sim) - 1):
        a = kept_chunks_sim[i]["norm"]
        b = kept_chunks_sim[i + 1]["norm"]
        if len(a) >= 2 and len(b) >= 2:
            tail = a[-min(6, len(a)) :]
            head = b[: min(6, len(b))]
            if len(tail) >= 2 and tail == head[: len(tail)]:
                warnings.append(
                    f"保留段 #{kept_chunks_sim[i]['id']:02d} 结尾与 #{kept_chunks_sim[i+1]['id']:02d} 开头出现重复拼接"
                )

    result = {
        "ok": len(errors) == 0,
        "clean": len(errors) == 0 and len(warnings) == 0,
        "segment_count": len(valid_segments),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "kept_segments_preview": [
            {"seg": c["id"], "range": f"{c['start']:.2f}-{c['end']:.2f}", "text": c["text"]}
            for c in kept_chunks_sim
        ],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if errors:
        sys.exit(1)


def probe_duration(media_path: Path) -> Optional[float]:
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
                str(media_path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return float(out)
    except Exception:
        return None


def detect_long_silences(media_path: Path, noise_db: float = -35.0, min_dur: float = 1.0) -> List[Dict[str, float]]:
    """可靠解析 silencedetect（含片尾未闭合长静音），绝不漏报结尾死静音。"""
    total_dur = probe_duration(media_path)
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(media_path),
        "-vn",
        "-af",
        f"silencedetect=n={noise_db}dB:d={min_dur}",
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
    spans: List[Dict[str, float]] = []
    cur_start: Optional[float] = None
    for line in proc.stderr.splitlines():
        m_start = re.search(r"silence_start:\s*(-?\d+(?:\.\d+)?)", line)
        if m_start:
            cur_start = max(0.0, float(m_start.group(1)))
            continue
        m_end = re.search(r"silence_end:\s*(-?\d+(?:\.\d+)?)", line)
        if m_end:
            e = max(0.0, float(m_end.group(1)))
            s = cur_start if cur_start is not None else 0.0
            if e - s >= min_dur:
                spans.append({"start": round(s, 2), "end": round(e, 2), "duration": round(e - s, 2)})
            cur_start = None
    if cur_start is not None and total_dur is not None and total_dur - cur_start >= min_dur:
        spans.append(
            {
                "start": round(cur_start, 2),
                "end": round(total_dur, 2),
                "duration": round(total_dur - cur_start, 2),
            }
        )
    return spans


def build_splice_reel(
    media_path: Path,
    splice_points: List[float],
    duration_sec: Optional[float],
    out_reel: Path,
    half_window: float = 1.5,
) -> List[Dict[str, Any]]:
    """
    将每个剪辑拼接点前后各 half_window 秒抽出来，用轻柔短提示音分隔拼成一条短音频，
    让 AI 听 20~40 秒即可一次性核验全部拼接点是否吞字/爆音/重复，无需反复通听数分钟全片。
    """
    pts = sorted(p for p in splice_points if p > 0.0 and (duration_sec is None or p < duration_sec))
    if not pts:
        return []

    # 合并重叠或极近的抽检窗口，避免重复听同一句
    windows: List[Tuple[float, float, List[float]]] = []
    for p in pts:
        s = max(0.0, p - half_window)
        e = min(duration_sec, p + half_window) if duration_sec else (p + half_window)
        if e - s < 0.2:
            continue
        if windows and s <= windows[-1][1] + 0.35:
            prev_s, prev_e, prev_pts = windows[-1]
            windows[-1] = (prev_s, max(prev_e, e), prev_pts + [p])
        else:
            windows.append((s, e, [p]))

    if not windows:
        return []

    out_reel.parent.mkdir(parents=True, exist_ok=True)
    # 构建单遍 FFmpeg 滤镜：提取各窗口并在段间插入 0.08s 轻提示音 + 0.22s 静音
    filter_parts: List[str] = []
    concat_tags: List[str] = []
    reel_map: List[Dict[str, Any]] = []
    cursor = 0.0

    for idx, (ws, we, covered_pts) in enumerate(windows):
        filter_parts.append(
            f"[0:a]atrim=start={ws:.3f}:end={we:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=16000:channel_layouts=mono[w{idx}]"
        )
        concat_tags.append(f"[w{idx}]")
        dur = we - ws
        reel_map.append(
            {
                "clip_index": idx + 1,
                "reel_range_sec": [round(cursor, 2), round(cursor + dur, 2)],
                "source_range_sec": [round(ws, 2), round(we, 2)],
                "splice_points_sec": [round(x, 2) for x in covered_pts],
            }
        )
        cursor += dur
        if idx < len(windows) - 1:
            filter_parts.append(
                f"sine=frequency=720:sample_rate=16000:duration=0.08,volume=-18dB,"
                f"apad=whole_dur=0.30[sep{idx}]"
            )
            concat_tags.append(f"[sep{idx}]")
            cursor += 0.30

    fc = ";".join(filter_parts) + f";{''.join(concat_tags)}concat=n={len(concat_tags)}:v=0:a=1[out]"
    fc_script_path: Optional[str] = None
    if len(fc) > 4000:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as tf:
            tf.write(fc)
            fc_script_path = tf.name
    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(media_path),
        ]
        if fc_script_path:
            # 优先使用 FFmpeg 7+ 标准的 -/filter_complex，旧版回退 -filter_complex_script
            try:
                subprocess.run(
                    cmd
                    + [
                        "-/filter_complex",
                        fc_script_path,
                        "-map",
                        "[out]",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        "-b:a",
                        "32k",
                        str(out_reel),
                    ],
                    check=True,
                )
            except subprocess.CalledProcessError:
                subprocess.run(
                    cmd
                    + [
                        "-filter_complex_script",
                        fc_script_path,
                        "-map",
                        "[out]",
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        "-b:a",
                        "32k",
                        str(out_reel),
                    ],
                    check=True,
                )
        else:
            subprocess.run(
                cmd
                + [
                    "-filter_complex",
                    fc,
                    "-map",
                    "[out]",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-b:a",
                    "32k",
                    str(out_reel),
                ],
                check=True,
            )
    finally:
        if fc_script_path and os.path.exists(fc_script_path):
            os.remove(fc_script_path)
    return reel_map


def cmd_verify_output(args: argparse.Namespace) -> None:
    video_path = Path(args.video).resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"找不到待复检媒体文件：{video_path}")

    duration_sec = probe_duration(video_path)
    warnings: List[str] = []
    long_silences = detect_long_silences(
        video_path, noise_db=args.silence_db, min_dur=args.max_silence
    )
    for sp in long_silences:
        warnings.append(
            f"成片存在残留长静音：{sp['start']:.2f}s - {sp['end']:.2f}s（时长 {sp['duration']:.2f}s）"
        )

    # 对成品/草稿重新转写得到的词级 JSON 做残留问题复检（重复重录、结巴、句内重启）
    transcript_issues: List[Dict[str, Any]] = []
    if args.words_json:
        wpath = Path(args.words_json).resolve()
        if wpath.exists():
            chunks_v = build_chunks(load_words(wpath), pause_threshold=0.35)
            found = detect_chunk_issues(chunks_v, long_pause_sec=args.max_silence)
            cmap = {c["id"]: c for c in chunks_v}
            for cid in sorted(found.keys()):
                ch = cmap[cid]
                transcript_issues.append(
                    {"chunk_id": cid, "range": f"{ch['start']:.2f}s - {ch['end']:.2f}s", "text": ch["text"], "notes": found[cid]}
                )
                warnings.append(f"成片 {ch['start']:.2f}s-{ch['end']:.2f}s 疑似残留问题：{'；'.join(found[cid])}")

    extracted_audio: Optional[str] = None
    if args.extract_audio:
        out_audio = Path(args.extract_audio).resolve()
        out_audio.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(video_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "32k",
                str(out_audio),
            ],
            check=True,
        )
        extracted_audio = str(out_audio)

    splice_reel_path: Optional[str] = None
    reel_map: List[Dict[str, Any]] = []
    if args.splice_reel and args.splice_points:
        raw_pts = [float(x.strip()) for x in str(args.splice_points).split(",") if x.strip()]
        out_reel = Path(args.splice_reel).resolve()
        reel_map = build_splice_reel(
            media_path=video_path,
            splice_points=raw_pts,
            duration_sec=duration_sec,
            out_reel=out_reel,
            half_window=args.splice_window,
        )
        if reel_map and out_reel.exists():
            splice_reel_path = str(out_reel)

    result = {
        "video": str(video_path),
        "duration_sec": round(duration_sec, 2) if duration_sec is not None else None,
        "ok": len(warnings) == 0,
        "warning_count": len(warnings),
        "long_silences": long_silences,
        "transcript_issues": transcript_issues,
        "warnings": warnings,
        "extracted_audio": extracted_audio,
        "splice_reel": splice_reel_path,
        "splice_reel_map": reel_map,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="口播精剪结构化分析、方案预检与成片复检工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="将词级 JSON 转为结构化审阅稿并自动标记疑似问题")
    p_prep.add_argument("--words-json", required=True, help="extract_srt.py 导出的词级 JSON 路径")
    p_prep.add_argument(
        "--script",
        default="auto",
        help="可选：参考口播稿路径；传 auto 自动扫描当前目录（没有则跳过），传 none 显式禁用",
    )
    p_prep.add_argument("--workdir", default=".", help="auto 扫描参考口播稿的目录（默认当前目录）")
    p_prep.add_argument("--output", default=".rough_cut_review.md", help="输出结构化审阅稿路径")
    p_prep.add_argument("--pause-threshold", type=float, default=0.35, help="自然语块停顿切分阈值（秒）")
    p_prep.add_argument("--long-pause", type=float, default=0.60, help="长停顿标记阈值（秒）")
    p_prep.set_defaults(func=cmd_prepare)

    p_vplan = sub.add_parser("verify-plan", help="剪前校验 keep_segments.json 是否存在吞字切点或残留重复")
    p_vplan.add_argument("--words-json", required=True, help="原始词级 JSON 路径")
    p_vplan.add_argument("--segments", required=True, help="keep_segments.json 路径")
    p_vplan.set_defaults(func=cmd_verify_plan)

    p_vout = sub.add_parser("verify-output", help="剪后复检精剪音频/视频是否存在残留长静音并按需导出检查音频或拼接点串烧")
    p_vout.add_argument("--video", required=True, help="精剪音频或视频路径（支持 .mp3 / .m4a / .mp4）")
    p_vout.add_argument("--silence-db", type=float, default=-35.0, help="静音检测阈值 dB")
    p_vout.add_argument("--max-silence", type=float, default=1.0, help="允许的最大停顿秒数（超过即告警）")
    p_vout.add_argument("--words-json", default="", help="可选：对草稿/成片重新转写得到的词级 JSON，用于自动复检残留重复与口误")
    p_vout.add_argument("--extract-audio", default="", help="可选：导出轻量 MP3 全片音频路径供复听")
    p_vout.add_argument("--splice-points", default="", help="可选：逗号分隔的拼接点秒数（来自 rough_cut.py 的 splice_points_sec）")
    p_vout.add_argument("--splice-reel", default="", help="可选：输出拼接点串烧短音频路径（仅抽检拼接点前后，20~40 秒即可听完全片切点）")
    p_vout.add_argument("--splice-window", type=float, default=1.5, help="每个拼接点前后各截取秒数（默认 1.5s）")
    p_vout.set_defaults(func=cmd_verify_output)

    args = parser.parse_args()
    if args.command == "prepare" and str(args.script).lower() == "none":
        args.script = ""
    args.func(args)


if __name__ == "__main__":
    main()
