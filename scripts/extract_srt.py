#!/usr/bin/env python3
"""
阶段 2（及阶段 1 辅助转写）：Whisper 中文精准字幕提取脚本
功能：
1. 优先使用 faster-whisper，未安装时自动回退到 openai-whisper
2. 注入简体中文 initial_prompt，减少繁体混杂
3. 自动按单行最大字数（默认 16 字）与标点智能断句，生成标准 口播字幕文件.srt
4. 可选导出词级时间戳 JSON（供阶段 1 去废话分析或阶段 3 Remotion 词级高亮使用）
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_PROMPT = "以下是普通话简体中文口播内容，语句流畅，使用标准中文标点符号。"


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours = ms_total // 3_600_000
    minutes = (ms_total % 3_600_000) // 60_000
    secs = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def split_segment_by_length(
    start: float,
    end: float,
    text: str,
    max_chars: int,
) -> List[Dict[str, Any]]:
    """按标点与最大单行字数拆分长字幕，线性估算子段时间戳。"""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [{"start": start, "end": end, "text": cleaned}]

    # 先按常见中文/英文停顿标点切分
    parts = [p.strip() for p in re.split(r"(?<=[，。！？；、,.!?;])", cleaned) if p.strip()]
    chunks: List[str] = []
    buf = ""
    for part in parts:
        if len(buf) + len(part) <= max_chars:
            buf += part
        else:
            if buf:
                chunks.append(buf)
            # 若单个分句仍超过 max_chars，硬切
            while len(part) > max_chars:
                chunks.append(part[:max_chars])
                part = part[max_chars:]
            buf = part
    if buf:
        chunks.append(buf)

    total_len = sum(len(c) for c in chunks) or 1
    dur = max(0.05, end - start)
    cursor = start
    result: List[Dict[str, Any]] = []
    for idx, chunk in enumerate(chunks):
        ratio = len(chunk) / total_len
        next_cursor = end if idx == len(chunks) - 1 else min(end, cursor + dur * ratio)
        result.append({"start": cursor, "end": next_cursor, "text": chunk})
        cursor = next_cursor
    return result


def transcribe_with_faster_whisper(
    input_path: Path,
    model_name: str,
    device: str,
    language: str,
    prompt: str,
) -> List[Dict[str, Any]]:
    from faster_whisper import WhisperModel  # type: ignore

    if device == "auto":
        try:
            import ctranslate2  # type: ignore

            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"

    compute_type = "float16" if device == "cuda" else "int8"
    model = WhisperModel(model_name, device=device, compute_type=compute_type)
    segments_iter, _ = model.transcribe(
        str(input_path),
        language=language,
        initial_prompt=prompt,
        vad_filter=True,
        word_timestamps=True,
    )

    items: List[Dict[str, Any]] = []
    for seg in segments_iter:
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
    return items


def transcribe_with_openai_whisper(
    input_path: Path,
    model_name: str,
    language: str,
    prompt: str,
) -> List[Dict[str, Any]]:
    import whisper  # type: ignore

    model = whisper.load_model(model_name)
    res = model.transcribe(
        str(input_path),
        language=language,
        initial_prompt=prompt,
        word_timestamps=True,
    )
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

    parser = argparse.ArgumentParser(description="使用 Whisper 提取简体中文精准 SRT 字幕")
    parser.add_argument("--input", required=True, help="输入音视频路径")
    parser.add_argument("--output", default="口播字幕文件.srt", help="输出 SRT 文件路径")
    parser.add_argument("--model", default="large-v3-turbo", help="Whisper 模型名（默认 large-v3-turbo）")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="推理设备")
    parser.add_argument("--language", default="zh", help="识别语言（默认 zh）")
    parser.add_argument("--max-chars", type=int, default=16, help="单行最大字数（默认 16）")
    parser.add_argument("--words-json", default="", help="可选：导出带词级时间戳的 JSON 文件路径")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="简体中文引导提示词")
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()

    if not input_path.exists():
        raise FileNotFoundError(f"找不到输入文件：{input_path}")

    engine = ""
    try:
        raw_items = transcribe_with_faster_whisper(
            input_path, args.model, args.device, args.language, args.prompt
        )
        engine = "faster-whisper"
    except ImportError:
        try:
            raw_items = transcribe_with_openai_whisper(
                input_path, args.model, args.language, args.prompt
            )
            engine = "openai-whisper"
        except ImportError as exc:
            raise RuntimeError(
                "未检测到 faster-whisper 或 openai-whisper，请先征得用户同意后安装依赖。"
            ) from exc

    srt_entries: List[Dict[str, Any]] = []
    for item in raw_items:
        srt_entries.extend(
            split_segment_by_length(item["start"], item["end"], item["text"], args.max_chars)
        )

    write_srt(srt_entries, output_path)

    if args.words_json:
        words_path = Path(args.words_json).resolve()
        words_path.write_text(json.dumps(raw_items, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "engine": engine,
                "model": args.model,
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
