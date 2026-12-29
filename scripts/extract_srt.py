#!/usr/bin/env python3
"""
阶段 2（及阶段 1 辅助转写）：Whisper 精准字幕提取脚本
功能：
1. 优先使用 faster-whisper，未安装时自动回退到 openai-whisper
2. 中文场景自动注入简体中文 initial_prompt，减少繁体混杂；非中文场景不强行注入中文提示词
3. 真正基于词级时间戳（word_timestamps）按标点与单行最大字数智能断句，不拦腰截断英文单词/数字，避免字幕时间漂移
4. 支持行尾标点剥离策略（默认去行尾标点，可选保留问号/感叹号或全部保留）
5. 可选导出词级时间戳 JSON（供阶段 1 去废话分析或阶段 3 Remotion 词级高亮使用）
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_ZH_PROMPT = "以下是普通话简体中文口播内容，语句流畅，使用标准中文标点符号。"

TRAILING_ALL_PUNCT_RE = re.compile(r"[，。！？；：、,.!?;:…~]+$")
TRAILING_SOFT_PUNCT_RE = re.compile(r"[，。；：、,.;:…~]+$")
CLAUSE_END_RE = re.compile(r"[，。！？；、,.!?;]$")
TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9]+(?:[.'’/_-][A-Za-z0-9]+)*|\s+|.")


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours = ms_total // 3_600_000
    minutes = (ms_total % 3_600_000) // 60_000
    secs = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def clean_trailing_punct(text: str, mode: str = "strip") -> str:
    """
    行尾标点处理策略：
    - strip: 保留句中标点，去除所有行尾标点（默认）
    - keep-expressive: 保留句末问号/感叹号（？！?!），去除句末逗号/句号等
    - keep-all: 保留所有标点
    """
    s = re.sub(r"\s+", " ", text).strip()
    if mode == "keep-all":
        return s
    if mode == "keep-expressive":
        return TRAILING_SOFT_PUNCT_RE.sub("", s).strip()
    return TRAILING_ALL_PUNCT_RE.sub("", s).strip()


def split_preserving_words(text: str, max_chars: int) -> List[str]:
    """按标点与完整词边界拆分长句，绝不把英文单词或数字串从中间拦腰截断。"""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    # 先按常见停顿标点切分
    clauses = [p.strip() for p in re.split(r"(?<=[，。！？；、,.!?;])", cleaned) if p.strip()]
    chunks: List[str] = []
    buf = ""

    def flush_buf() -> None:
        nonlocal buf
        if buf.strip():
            chunks.append(buf.strip())
        buf = ""

    for clause in clauses:
        if len(buf) + len(clause) <= max_chars:
            buf += clause
            continue
        flush_buf()
        if len(clause) <= max_chars:
            buf = clause
            continue

        # 单个分句超长：按词/字 token 切分，完整保留英文单词与数字
        tokens = TOKEN_SPLIT_RE.findall(clause)
        for tok in tokens:
            if not buf and tok.isspace():
                continue
            if len(buf) + len(tok) <= max_chars:
                buf += tok
            else:
                if buf.strip():
                    flush_buf()
                    if tok.isspace():
                        continue
                    buf = tok
                else:
                    # 极少数超长单个英文词超过 max_chars，整词保留不硬拆
                    buf = tok
                    flush_buf()
    flush_buf()
    return chunks


def split_segment_with_words(
    start: float,
    end: float,
    text: str,
    words: Optional[List[Dict[str, Any]]],
    max_chars: int,
    punct_mode: str = "strip",
) -> List[Dict[str, Any]]:
    """
    优先直接用 Whisper 词级时间戳把分段拆成自然字幕条；
    若无词级时间戳，则按词边界切分并按字数比例回退估算时间戳。
    """
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []

    if len(cleaned) <= max_chars:
        final_text = clean_trailing_punct(cleaned, punct_mode)
        return [{"start": start, "end": end, "text": final_text}] if final_text else []

    # 路径 A：存在有效词级时间戳 -> 直接按词聚合，精确锚定每条字幕首尾真实时间
    valid_words = [
        w
        for w in (words or [])
        if str(w.get("word", "")).strip() and float(w.get("end", 0)) >= float(w.get("start", 0))
    ]
    if valid_words:
        groups: List[List[Dict[str, Any]]] = []
        cur: List[Dict[str, Any]] = []
        cur_text = ""

        def push_cur() -> None:
            nonlocal cur, cur_text
            if cur:
                groups.append(cur)
                cur = []
                cur_text = ""

        for w in valid_words:
            piece = str(w["word"])
            # 判断与前一个词间停顿是否明显（>= 0.45s 自动自然断行）
            gap_break = bool(cur) and (float(w["start"]) - float(cur[-1]["end"]) >= 0.45)
            candidate = (cur_text + piece).strip()

            if cur and (gap_break or (len(candidate) > max_chars and len(cur_text.strip()) >= max(3, max_chars // 3))):
                push_cur()
                cur = [w]
                cur_text = piece
            else:
                cur.append(w)
                cur_text += piece

            # 遇到句末停顿标点且当前行已较充实（>= 55% max_chars）即自然换行
            if CLAUSE_END_RE.search(cur_text.strip()) and len(cur_text.strip()) >= max(5, int(max_chars * 0.55)):
                push_cur()

        push_cur()

        result: List[Dict[str, Any]] = []
        for idx, grp in enumerate(groups):
            raw_line = "".join(str(x["word"]) for x in grp)
            final_text = clean_trailing_punct(raw_line, punct_mode)
            if not final_text:
                continue
            g_start = max(start, float(grp[0]["start"]))
            g_end = min(end, float(grp[-1]["end"]))
            if g_end <= g_start:
                g_end = min(end, g_start + 0.15)
            # 防止与前一条字幕时间倒挂
            if result and g_start < result[-1]["end"]:
                g_start = result[-1]["end"]
                if g_end <= g_start:
                    g_end = g_start + 0.1
            result.append({"start": round(g_start, 3), "end": round(g_end, 3), "text": final_text})

        if result:
            return result

    # 路径 B：无词级时间戳时按词边界拆分 + 字符比例估算
    chunks = split_preserving_words(cleaned, max_chars)
    total_len = sum(len(c) for c in chunks) or 1
    dur = max(0.05, end - start)
    cursor = start
    fallback_result: List[Dict[str, Any]] = []
    for idx, chunk in enumerate(chunks):
        ratio = len(chunk) / total_len
        next_cursor = end if idx == len(chunks) - 1 else min(end, cursor + dur * ratio)
        final_text = clean_trailing_punct(chunk, punct_mode)
        if final_text:
            fallback_result.append(
                {"start": round(cursor, 3), "end": round(next_cursor, 3), "text": final_text}
            )
        cursor = next_cursor
    return fallback_result


def log_progress(msg: str) -> None:
    """向 stderr 实时刷出进度日志（不污染 stdout JSON），避免后台长时间转写被误判卡死。"""
    print(f"[extract_srt] {msg}", file=sys.stderr, flush=True)


def resolve_cpu_threads(requested: int) -> int:
    """跨机器自适应 CPU 线程数：避免写死 4 线程浪费多核，也避免超线程满载拖慢系统。"""
    if requested and requested > 0:
        return requested
    logical = os.cpu_count() or 4
    if logical <= 4:
        return logical
    if logical <= 8:
        return max(4, logical - 1)
    # 12/16+ 逻辑核通常对应 6~8+ 物理核，取约 2/3 并封顶 12 兼顾吞吐与内存带宽
    return min(12, max(6, (logical * 2) // 3))


def transcribe_with_faster_whisper(
    input_path: Path,
    model_name: str,
    device: str,
    language: Optional[str],
    prompt: Optional[str],
    beam_size: int = 5,
    cpu_threads: int = 0,
    fast_mode: bool = False,
) -> tuple[List[Dict[str, Any]], str, str]:
    from faster_whisper import WhisperModel  # type: ignore

    if device == "auto":
        try:
            import ctranslate2  # type: ignore

            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"

    # 跨硬件自适应：--fast 粗剪模式下，纯 CPU 自动选用更快的 large-v3-turbo，有 CUDA 独显仍直接跑 large-v3
    resolved_model = model_name
    if resolved_model == "auto":
        resolved_model = "large-v3-turbo" if (fast_mode and device == "cpu") else "large-v3"

    effective_beam = 1 if fast_mode else max(1, beam_size)
    effective_threads = resolve_cpu_threads(cpu_threads) if device == "cpu" else 0
    compute_type = "float16" if device == "cuda" else "int8"

    log_progress(
        f"正在加载 faster-whisper 模型 {resolved_model} "
        f"(device={device}, compute={compute_type}, beam={effective_beam}"
        + (f", cpu_threads={effective_threads}" if device == "cpu" else "")
        + ")..."
    )
    model_kwargs: Dict[str, Any] = {"device": device, "compute_type": compute_type}
    if device == "cpu" and effective_threads > 0:
        model_kwargs["cpu_threads"] = effective_threads

    try:
        model = WhisperModel(resolved_model, **model_kwargs)
    except Exception as exc:
        # 若用户环境离线且未缓存 large-v3-turbo，优雅回退至 large-v3
        if resolved_model != "large-v3":
            log_progress(f"模型 {resolved_model} 加载失败（{exc}），自动回退至 large-v3...")
            resolved_model = "large-v3"
            model = WhisperModel(resolved_model, **model_kwargs)
        else:
            raise

    kwargs: Dict[str, Any] = {
        "vad_filter": True,
        "vad_parameters": {
            "min_silence_duration_ms": 300,
            "speech_pad_ms": 80,
        },
        "word_timestamps": True,
        "beam_size": effective_beam,
        "best_of": effective_beam,
        "temperature": 0.0,
        "condition_on_previous_text": False,
    }
    if language and language.lower() != "auto":
        kwargs["language"] = language
    if prompt:
        kwargs["initial_prompt"] = prompt

    log_progress(f"开始转写：{input_path.name}（正在离线推理，请耐心等待）")
    segments_iter, _ = model.transcribe(str(input_path), **kwargs)

    items: List[Dict[str, Any]] = []
    for idx, seg in enumerate(segments_iter, start=1):
        words = []
        if seg.words:
            for w in seg.words:
                words.append({"start": float(w.start), "end": float(w.end), "word": w.word})
        items.append(
            {
                "start": float(seg.start),
                "end": float(seg.end),
                "text": seg.text.strip(),
                "words": words,
            }
        )
        if idx % 10 == 0:
            log_progress(f"已转写 {idx} 段（进度至 {seg.end:.1f}s）...")
    log_progress(f"转写完成，共 {len(items)} 段。")
    return items, resolved_model, device


def transcribe_with_openai_whisper(
    input_path: Path,
    model_name: str,
    device: str,
    language: Optional[str],
    prompt: Optional[str],
) -> List[Dict[str, Any]]:
    import whisper  # type: ignore

    resolved_device = None if device == "auto" else device
    log_progress(f"正在加载 openai-whisper 兜底模型 {model_name} (device={device})...（建议安装 faster-whisper 以获得 VAD 精准切点与 3~4 倍提速）")
    model = whisper.load_model(model_name, device=resolved_device)
    kwargs: Dict[str, Any] = {
        "word_timestamps": True,
        "beam_size": 5,
        "best_of": 5,
        "temperature": 0.0,
        "condition_on_previous_text": False,
        "verbose": False,
    }
    if language and language.lower() != "auto":
        kwargs["language"] = language
    if prompt:
        kwargs["initial_prompt"] = prompt

    log_progress(f"开始转写：{input_path.name}（纯 CPU 处理 3~10 分钟长口播通常需要数分钟，属正常计算中，请耐心等待）")
    res = model.transcribe(str(input_path), **kwargs)
    items: List[Dict[str, Any]] = []
    for seg in res.get("segments", []):
        words = [
            {"start": float(w["start"]), "end": float(w["end"]), "word": w["word"]}
            for w in seg.get("words", [])
        ]
        items.append(
            {
                "start": float(seg["start"]),
                "end": float(seg["end"]),
                "text": str(seg["text"]).strip(),
                "words": words,
            }
        )
    log_progress(f"转写完成，共 {len(items)} 段。")
    return items


def write_srt(entries: List[Dict[str, Any]], output_path: Path) -> None:
    blocks: List[str] = []
    for i, item in enumerate(entries, start=1):
        blocks.append(
            f"{i}\n"
            f"{format_srt_time(item['start'])} --> {format_srt_time(item['end'])}\n"
            f"{item['text']}\n"
        )
    output_path.write_text("\n".join(blocks), encoding="utf-8")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="使用 Whisper 提取精准词级对齐 SRT 字幕")
    parser.add_argument("--input", required=True, help="输入音视频路径")
    parser.add_argument("--output", default="口播字幕文件.srt", help="输出 SRT 文件路径")
    parser.add_argument(
        "--model",
        default="auto",
        help="Whisper 模型名（默认 auto：普通模式用 large-v3；--fast 粗剪模式在纯 CPU 自动用 large-v3-turbo，有独显仍用 large-v3）",
    )
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="推理设备")
    parser.add_argument("--fast", action="store_true", help="粗剪快速定位模式：beam_size=1 且纯 CPU 自动用 large-v3-turbo（提速 4~6 倍）")
    parser.add_argument("--beam-size", type=int, default=5, help="解码 beam_size（默认 5；--fast 模式下自动设为 1）")
    parser.add_argument("--cpu-threads", type=int, default=0, help="CPU 推理线程数（默认 0 自动按本机核心数自适应）")
    parser.add_argument("--language", default="zh", help="识别语言（默认 zh；传 auto 自动检测）")
    parser.add_argument("--max-chars", type=int, default=16, help="单行最大字数（默认 16，完整保留英文词）")
    parser.add_argument(
        "--trailing-punct",
        default="strip",
        choices=["strip", "keep-expressive", "keep-all"],
        help="行尾标点策略：strip=去行尾标点（默认），keep-expressive=保留问号感叹号，keep-all=全保留",
    )
    parser.add_argument("--words-json", default="", help="可选：导出带词级时间戳的 JSON 文件路径")
    parser.add_argument("--prompt", default=None, help="可选：自定义引导提示词（zh 默认自动注入简体中文提示词）")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()

    if not input_path.exists():
        raise FileNotFoundError(f"找不到输入文件：{input_path}")

    effective_prompt = args.prompt
    if effective_prompt is None and str(args.language).lower().startswith("zh"):
        effective_prompt = DEFAULT_ZH_PROMPT

    engine = ""
    used_model = args.model
    used_device = args.device
    try:
        raw_items, used_model, used_device = transcribe_with_faster_whisper(
            input_path,
            args.model,
            args.device,
            args.language,
            effective_prompt,
            beam_size=args.beam_size,
            cpu_threads=args.cpu_threads,
            fast_mode=args.fast,
        )
        engine = "faster-whisper"
    except ImportError:
        fallback_model = "large-v3" if args.model == "auto" else args.model
        try:
            raw_items = transcribe_with_openai_whisper(
                input_path, fallback_model, args.device, args.language, effective_prompt
            )
            engine = "openai-whisper"
            used_model = fallback_model
        except ImportError as exc:
            raise RuntimeError(
                "未检测到 faster-whisper 或 openai-whisper，请先征得用户同意后安装依赖。"
            ) from exc

    srt_entries: List[Dict[str, Any]] = []
    for item in raw_items:
        srt_entries.extend(
            split_segment_with_words(
                start=item["start"],
                end=item["end"],
                text=item["text"],
                words=item.get("words"),
                max_chars=args.max_chars,
                punct_mode=args.trailing_punct,
            )
        )

    write_srt(srt_entries, output_path)

    if args.words_json:
        words_path = Path(args.words_json).resolve()
        words_path.write_text(json.dumps(raw_items, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "engine": engine,
                "model": used_model,
                "device": used_device,
                "fast_mode": args.fast,
                "language": args.language,
                "trailing_punct": args.trailing_punct,
                "output_srt": str(output_path),
                "subtitle_count": len(srt_entries),
                "words_json": str(Path(args.words_json).resolve()) if args.words_json else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
