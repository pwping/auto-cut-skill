#!/usr/bin/env python3
"""
第 3 步：生成前 N 秒（默认 20 秒）「精做样片 × 字幕样式 × BGM」交互式审片页（风格与字幕预览.html）
特性：
1. 左侧冷雾蓝灰画廊舞台（视频居中 + 正下方悬浮播控条）+ 右侧浅雾选型栏（视觉风格 / 字幕样式 / BGM）
2. 默认将预览样片按长边 <= 960px 轻量化压缩并 Base64 内联进单文件 HTML，兼容编辑器内置 Webview 与任意浏览器
3. 关键词高亮零业务硬编码：默认高亮英文与数字，支持通过 --keywords / --keywords-json 注入当前视频专属关键词
4. 支持任意画幅比（16:9 / 9:16 / 1:1 / 3:4 / 4:3 等）、自定义预览时长、动态音频 MIME 兜底，并回传真实 bgm_path 与推荐 bgm_volume_db
"""

import argparse
import base64
import html as html_lib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple


def parse_srt_time(ts: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", ts.strip())
    if not m:
        return 0.0
    h, mi, s, ms = map(int, m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000.0


def load_srt_preview(srt_path: Path, max_sec: float = 20.5) -> List[Dict[str, Any]]:
    """读取 SRT 中前 max_sec 秒内的字幕条目，保留句中标点、去除行尾标点。"""
    if not srt_path.exists():
        return []
    text = srt_path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = re.split(r"\r?\n\r?\n+", text.strip())
    items: List[Dict[str, Any]] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_line = lines[1] if "-->" in lines[1] else (lines[0] if "-->" in lines[0] else "")
        if "-->" not in time_line:
            continue
        parts = time_line.split("-->")
        start = parse_srt_time(parts[0])
        end = parse_srt_time(parts[1])
        if start > max_sec:
            continue
        content_lines = lines[2:] if "-->" in lines[1] else lines[1:]
        content = re.sub(r"[，。！？；：、,.!?;:…~]+$", "", " ".join(content_lines).strip()).strip()
        if content:
            items.append({"start": round(start, 3), "end": round(min(end, max_sec), 3), "text": content})
    return items


def parse_aspect_ratio(aspect: str) -> Tuple[str, float]:
    """解析 W:H 或 W/H 画幅字符串，返回 (CSS aspect-ratio, 宽高比 w/h)。"""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*[:/]\s*(\d+(?:\.\d+)?)\s*$", aspect)
    if not m:
        raise ValueError(f"无效画幅格式：{aspect}（请使用如 16:9、9:16、1:1、3:4、4:3）")
    w, h = float(m.group(1)), float(m.group(2))
    if w <= 0 or h <= 0:
        raise ValueError(f"画幅宽高必须大于 0：{aspect}")
    w_str = f"{int(w)}" if w.is_integer() else f"{w:g}"
    h_str = f"{int(h)}" if h.is_integer() else f"{h:g}"
    return f"{w_str} / {h_str}", w / h


def safe_json_for_script(obj: Any) -> str:
    """将对象安全序列化为可内联进 <script> 标签的 JSON，防止 </script> 闭合注入。"""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


MINIMAL_FALLBACK_SUBTITLE = {
    "id": "basic-fallback",
    "name": "基础字幕",
    "desc": "未传入自定义字幕方案时的中性兜底样式",
    "css": "color: #ffffff; font-size: clamp(15px, 2.0vw, 24px); padding: 4px 12px; text-shadow: 0 2px 8px rgba(0, 0, 0, 0.75);",
}


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>样片审阅 · Auto Cut</title>
<style>
  :root {
    --stage-bg: #e2e9f0;
    --stage-ink: #13202c;
    --stage-muted: #4c6073;
    --dock-bg: rgba(246, 249, 251, 0.96);
    --dock-line: rgba(19, 32, 44, 0.11);
    --rail: #e2e9f0;
    --rail-card: #f5f8fb;
    --rail-hover: #ffffff;
    --rail-active: #ffffff;
    --rail-line: #c7d3df;
    --rail-ink: #13202c;
    --rail-muted: #4c6073;
    --teal: #0f766e;
    --teal-bright: #0d9488;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif;
  }

  * { box-sizing: border-box; }

  body {
    margin: 0;
    font-family: var(--sans);
    height: 100vh;
    overflow: hidden;
    display: grid;
    grid-template-columns: minmax(0, 1fr) 332px;
    background: var(--stage-bg);
    color: var(--stage-ink);
    -webkit-font-smoothing: antialiased;
  }
  @media (max-width: 920px) {
    body {
      height: auto;
      min-height: 100vh;
      overflow: visible;
      grid-template-columns: 1fr;
    }
  }

  .gallery {
    background: var(--stage-bg);
    padding: 28px 32px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 16px;
    min-width: 0;
  }
  @media (max-width: 920px) {
    .gallery { padding: 18px 14px 20px; }
  }

  .frame {
    position: relative;
    width: __FRAME_WIDTH__;
    height: __FRAME_HEIGHT__;
    max-width: __FRAME_MAX_WIDTH__;
    aspect-ratio: __ASPECT_RATIO__;
    max-height: 76vh;
    background: #10171f;
    border-radius: __FRAME_RADIUS__;
    overflow: hidden;
    box-shadow: __FRAME_SHADOW__;
  }
  .frame.is-portrait {
    outline: 8px solid #161d26;
    outline-offset: 0;
    background: #0b0f14;
  }
  video {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    cursor: pointer;
  }

  /* 实时字幕叠加层（与 Remotion SubtitleBar 样式 1:1 对齐） */
  .sub-layer {
    position: absolute;
    left: 0;
    right: 0;
    bottom: __SUB_BOTTOM__;
    display: flex;
    justify-content: center;
    padding: __SUB_LAYER_PADDING__;
    pointer-events: none;
    z-index: 10;
  }
  .sub-text {
    display: none;
    text-align: center;
    font-size: __SUB_BASE_FONT__;
    line-height: 1.28;
    font-weight: 700;
    max-width: 92%;
    word-break: break-word;
    transition: opacity 0.12s ease;
  }
  .sub-text.visible { display: inline-block; }

  __DYNAMIC_SUB_CSS__
  /* 强制按视频容器真实像素宽度等比缩放字号（ResizeObserver 实时写入 --sub-font-px，兜底静态安全像素），彻底杜绝 1080p 像素字号或 cqi 兼容问题导致巨字 */
  .frame .sub-text { font-size: var(--sub-font-px, __SUB_FALLBACK_FONT__) !important; }
  .frame .sub-text .kw { font-size: 1.08em !important; }

  .floating-dock {
    width: 100%;
    max-width: 980px;
    background: var(--dock-bg);
    backdrop-filter: blur(12px);
    border: 1px solid var(--dock-line);
    border-radius: 12px;
    padding: 9px 14px;
    display: flex;
    align-items: center;
    gap: 10px;
    box-shadow: 0 12px 30px rgba(19, 32, 44, 0.08);
  }
  .d-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    background: var(--stage-ink);
    color: #f6f9fb;
    border: 1px solid var(--stage-ink);
    border-radius: 8px;
    padding: 7px 13px;
    font-size: 13px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
    white-space: nowrap;
  }
  .d-btn svg { width: 14px; height: 14px; flex-shrink: 0; }
  .d-btn:hover { background: #1e3245; border-color: #1e3245; }
  .d-btn.ghost {
    background: transparent;
    color: var(--stage-ink);
    border-color: rgba(19, 32, 44, 0.18);
  }
  .d-btn.ghost:hover { background: rgba(19, 32, 44, 0.05); }

  .scrubber {
    flex: 1;
    height: 26px;
    display: flex;
    align-items: center;
    cursor: pointer;
    min-width: 80px;
  }
  .scrubber-track {
    width: 100%;
    height: 5px;
    background: rgba(19, 32, 44, 0.14);
    border-radius: 999px;
    overflow: hidden;
  }
  .scrubber-fill {
    height: 100%;
    width: 0%;
    background: var(--teal);
    border-radius: 999px;
  }
  .tc {
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
    font-size: 12px;
    color: var(--stage-muted);
    flex-shrink: 0;
  }

  .rail {
    background: var(--rail);
    color: var(--rail-ink);
    height: 100vh;
    display: flex;
    flex-direction: column;
    border-left: 1px solid var(--rail-line);
    min-height: 0;
  }
  @media (max-width: 920px) {
    .rail {
      height: auto;
      border-left: none;
      border-top: 1px solid var(--rail-line);
    }
  }
  .rail-head {
    padding: 20px 18px 14px;
    border-bottom: 1px solid var(--rail-line);
    flex-shrink: 0;
  }
  .rail-head h1 {
    margin: 0;
    font-size: 17px;
    font-weight: 700;
    letter-spacing: -0.01em;
  }
  .rail-head p {
    margin: 5px 0 0;
    font-size: 12px;
    color: var(--rail-muted);
    line-height: 1.45;
  }

  .rail-scroll {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 16px 18px 18px;
    display: flex;
    flex-direction: column;
    gap: 18px;
    scrollbar-width: thin;
    scrollbar-color: #b7c6d4 transparent;
  }
  .rail-scroll::-webkit-scrollbar { width: 6px; }
  .rail-scroll::-webkit-scrollbar-track { background: transparent; }
  .rail-scroll::-webkit-scrollbar-thumb { background: #b7c6d4; border-radius: 99px; }

  .rail-sec { display: flex; flex-direction: column; }
  .rail-sec + .rail-sec { padding-top: 16px; border-top: 1px solid var(--rail-line); }
  .rail-label {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 12px;
    font-weight: 600;
    color: var(--rail-muted);
    margin-bottom: 10px;
  }

  .style-list { display: flex; flex-direction: column; gap: 8px; }
  .sub-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .sub-card {
    text-align: left;
    background: var(--rail-card);
    border: 1px solid var(--rail-line);
    border-radius: 10px;
    padding: 10px 11px;
    color: var(--rail-ink);
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .sub-card:hover { background: var(--rail-hover); border-color: #9bb0c2; }
  .sub-card.active {
    background: var(--rail-active);
    border-color: var(--teal);
    box-shadow: inset 3px 0 0 var(--teal), 0 4px 12px rgba(19, 32, 44, 0.06);
  }
  .sub-card-head { display: flex; align-items: center; justify-content: space-between; gap: 4px; }
  .sub-card-name { font-size: 13px; font-weight: 600; }
  .sub-card-desc { margin-top: 4px; font-size: 11.5px; color: var(--rail-muted); line-height: 1.4; }

  .bgm-list { display: flex; flex-direction: column; gap: 7px; }
  .bgm-row {
    display: flex;
    align-items: center;
    gap: 8px;
    background: var(--rail-card);
    border: 1px solid var(--rail-line);
    border-radius: 10px;
    padding: 9px 10px 9px 12px;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .bgm-row:hover { background: var(--rail-hover); border-color: #9bb0c2; }
  .bgm-row.active {
    background: var(--rail-active);
    border-color: var(--teal);
    box-shadow: inset 3px 0 0 var(--teal), 0 4px 12px rgba(19, 32, 44, 0.06);
  }
  .bgm-main { flex: 1; min-width: 0; }
  .bgm-head { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .bgm-name {
    font-size: 13px;
    font-weight: 600;
    color: var(--rail-ink);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 155px;
  }
  .bgm-desc {
    margin-top: 3px;
    font-size: 11px;
    color: var(--rail-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .audition-btn {
    width: 30px;
    height: 30px;
    border-radius: 8px;
    border: 1px solid var(--rail-line);
    background: var(--rail);
    color: var(--rail-ink);
    display: grid;
    place-items: center;
    cursor: pointer;
    flex-shrink: 0;
    transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
  }
  .audition-btn:hover { border-color: var(--teal); color: var(--teal); }
  .audition-btn.playing { background: var(--teal); border-color: var(--teal); color: #ffffff; }
  .audition-btn svg { width: 13px; height: 13px; }
  .vol-row {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 8px;
    font-size: 11.5px;
    color: var(--rail-muted);
  }
  .vol-row input[type="range"] { flex: 1; accent-color: var(--teal); cursor: pointer; }

  .s-item {
    text-align: left;
    background: var(--rail-card);
    border: 1px solid var(--rail-line);
    border-radius: 10px;
    padding: 12px 13px;
    color: var(--rail-ink);
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .s-item:hover { background: var(--rail-hover); border-color: #9bb0c2; }
  .s-item.active {
    background: var(--rail-active);
    border-color: var(--teal);
    box-shadow: inset 3px 0 0 var(--teal), 0 4px 12px rgba(19, 32, 44, 0.06);
  }
  .s-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .s-name-wrap { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .s-name { font-size: 14px; font-weight: 600; }
  .s-desc { margin-top: 6px; font-size: 12px; color: var(--rail-muted); line-height: 1.48; }
  .sws { display: flex; gap: 4px; flex-shrink: 0; }
  .sw { width: 10px; height: 10px; border-radius: 50%; border: 1px solid rgba(19, 32, 44, 0.18); }
  .badge { font-size: 10.5px; font-weight: 600; padding: 1px 6px; border-radius: 4px; flex-shrink: 0; }
  .badge-ref { background: #fef3c7; color: #92400e; }
  .badge-ai { background: #e2ebf2; color: #3b5368; }

  .rail-foot {
    padding: 14px 18px 18px;
    border-top: 1px solid var(--rail-line);
    display: flex;
    flex-direction: column;
    gap: 10px;
    flex-shrink: 0;
    background: var(--rail);
  }
  .summary { font-size: 12.5px; color: var(--rail-muted); line-height: 1.5; }
  .summary b { color: var(--rail-ink); font-weight: 600; }
  .btn-copy {
    width: 100%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    background: var(--teal);
    color: #ffffff;
    border: none;
    border-radius: 9px;
    padding: 10px 14px;
    font-size: 13.5px;
    font-weight: 700;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.15s ease;
  }
  .btn-copy:hover { background: var(--teal-bright); }
  .btn-copy svg { width: 15px; height: 15px; }
  .mode-hint { font-size: 11px; color: var(--rail-muted); line-height: 1.4; text-align: center; }
  .fallback-box {
    display: none;
    width: 100%;
    font-size: 11.5px;
    font-family: var(--mono);
    color: var(--rail-ink);
    background: var(--rail-card);
    border: 1px solid var(--teal);
    border-radius: 7px;
    padding: 7px 9px;
    outline: none;
  }

  .d-btn:focus-visible,
  .sub-card:focus-visible,
  .s-item:focus-visible,
  .btn-copy:focus-visible,
  .scrubber:focus-visible {
    outline: 2px solid var(--teal-bright);
    outline-offset: 2px;
  }

  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { transition: none !important; }
  }
</style>
</head>
<body>
<main class="gallery">
  <div id="videoBox" class="frame">
    <video id="player" playsinline loop></video>
    <div class="sub-layer">
      <div id="subText" class="sub-text"></div>
    </div>
  </div>

  <div class="floating-dock">
    <button class="d-btn" id="btnToggle" type="button" aria-label="播放或暂停">
      <svg id="iconPlay" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.14v14l11-7-11-7z"/></svg>
      <svg id="iconPause" viewBox="0 0 24 24" fill="currentColor" style="display:none" aria-hidden="true"><rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/></svg>
      <span id="toggleLabel">播放</span>
    </button>
    <button class="d-btn ghost" id="btnRestart" type="button" aria-label="重播">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>
      <span>重播</span>
    </button>
    <div class="scrubber" id="scrubber" role="slider" tabindex="0" aria-label="播放进度" aria-valuemin="0" aria-valuemax="__PREVIEW_DURATION__" aria-valuenow="0">
      <div class="scrubber-track"><div class="scrubber-fill" id="scrubberFill"></div></div>
    </div>
    <span class="tc" id="timeInfo">00:00.0 / __PREVIEW_DURATION_FMT__</span>
  </div>
</main>

<aside class="rail" aria-label="视觉风格与字幕选型">
  <div class="rail-head">
    <h1>样片审阅</h1>
    <p>__TOPIC_DIRECTION__</p>
  </div>

  <div class="rail-scroll">
    <section class="rail-sec">
      <div class="rail-label">
        <span>视觉风格</span>
        <span id="styleCount"></span>
      </div>
      <div class="style-list" id="styleList"></div>
    </section>

    <section class="rail-sec">
      <div class="rail-label">
        <span>字幕样式</span>
        <span id="subCount"></span>
      </div>
      <div class="sub-grid" id="subList"></div>
    </section>

    <section class="rail-sec" id="bgmSection" style="display:none">
      <div class="rail-label">
        <span>背景音乐（可选）</span>
        <span id="bgmCount"></span>
      </div>
      <div class="bgm-list" id="bgmList"></div>
      <div class="vol-row" id="bgmVolRow" style="display:none">
        <span>配乐音量</span>
        <input type="range" id="bgmVol" min="5" max="100" value="__INIT_BGM_VOL__" aria-label="背景音乐音量" />
        <span id="bgmVolVal" style="font-family:var(--mono);width:36px;text-align:right;">__INIT_BGM_VOL__%</span>
      </div>
    </section>
  </div>

  <div class="rail-foot">
    <div class="summary" id="confirmSummary"></div>
    <button class="btn-copy" id="btnCopy" type="button">
      <svg id="iconCopy" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>
      <svg id="iconCheck" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" style="display:none" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>
      <span id="copyLabel">确认方案，开始渲染全片</span>
    </button>
    <div class="mode-hint" id="modeHint"></div>
    <input class="fallback-box" id="fallbackBox" type="text" readonly aria-label="可手动复制的确认方案" />
  </div>
</aside>

<script>
const STYLES = __STYLES_JSON__;
const SUBTITLE_STYLES = __SUB_STYLES_JSON__;
const SUBTITLES = __SUBTITLES_JSON__;
const BGM_OPTIONS = __BGM_JSON__;
const HIGHLIGHT_KEYWORDS = __KEYWORDS_JSON__;
const PREVIEW_DURATION = __PREVIEW_DURATION__;
const IS_PORTRAIT = __IS_PORTRAIT__;
const SUB_FONT_RATIO = __SUB_FONT_RATIO__;
const SUB_FONT_MIN_PX = __SUB_FONT_MIN_PX__;
const SUB_FONT_MAX_PX = __SUB_FONT_MAX_PX__;

let selectedStyleIdx = 0;
let selectedSubIdx = 0;
let selectedBgmIdx = 0;
let soloPlayingIdx = -1;

const player = document.getElementById("player");
const videoBox = document.getElementById("videoBox");
const subText = document.getElementById("subText");
const styleList = document.getElementById("styleList");
const subList = document.getElementById("subList");
const bgmSection = document.getElementById("bgmSection");
const bgmList = document.getElementById("bgmList");
const bgmVolRow = document.getElementById("bgmVolRow");
const bgmVol = document.getElementById("bgmVol");
const bgmVolVal = document.getElementById("bgmVolVal");
const timeInfo = document.getElementById("timeInfo");
const scrubber = document.getElementById("scrubber");
const scrubberFill = document.getElementById("scrubberFill");
const confirmSummary = document.getElementById("confirmSummary");
const btnToggle = document.getElementById("btnToggle");
const toggleLabel = document.getElementById("toggleLabel");
const iconPlay = document.getElementById("iconPlay");
const iconPause = document.getElementById("iconPause");
const btnCopy = document.getElementById("btnCopy");
const copyLabel = document.getElementById("copyLabel");
const iconCopy = document.getElementById("iconCopy");
const iconCheck = document.getElementById("iconCheck");
const modeHint = document.getElementById("modeHint");
const fallbackBox = document.getElementById("fallbackBox");

const IS_LIVE_SERVER =
  (location.protocol === "http:" || location.protocol === "https:") &&
  (location.hostname === "127.0.0.1" || location.hostname === "localhost");
const DEFAULT_BTN_TEXT = IS_LIVE_SERVER ? "确认方案，开始渲染全片" : "复制方案，发给 AI 开始渲染";
copyLabel.textContent = DEFAULT_BTN_TEXT;
modeHint.textContent = IS_LIVE_SERVER
  ? "点击确认后自动回传给 AI，无需复制粘贴"
  : "当前为离线/内置预览：点击复制后粘贴发给 AI（用本地链接打开可一键直达）";

const bgmSyncAudio = new Audio();
bgmSyncAudio.loop = true;
bgmSyncAudio.volume = __INIT_BGM_VOL__ / 100;

const soloAudio = new Audio();
soloAudio.volume = 0.65;
soloAudio.addEventListener("ended", () => { soloPlayingIdx = -1; renderBgmOptions(); });

document.getElementById("styleCount").textContent = STYLES.length === 1 ? "精做 1 套" : `${STYLES.length} 套候选`;
document.getElementById("subCount").textContent = `${SUBTITLE_STYLES.length} 款`;
if (BGM_OPTIONS.length > 0) {
  bgmSection.style.display = "flex";
  document.getElementById("bgmCount").textContent = `${BGM_OPTIONS.length} 项`;
}

function escapeHtml(str) {
  return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function escapeRegex(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// 通用关键词高亮：英文专有名词 + 数字单位 + 当前视频动态传入的 HIGHLIGHT_KEYWORDS（无业务硬编码）
const KW_REGEX = (() => {
  const customParts = (HIGHLIGHT_KEYWORDS || [])
    .filter((k) => typeof k === "string" && k.trim().length > 0)
    .sort((a, b) => b.length - a.length)
    .map(escapeRegex);
  const genericPatterns = [
    "[A-Za-z][A-Za-z0-9.+_-]{1,24}(?:\\s+[A-Za-z0-9.+_-]{1,16}){0,2}",
    "(?:US\\$|\\$|¥|€)?\\d+(?:\\.\\d+)?\\s*(?:%|倍|折|万|亿|元|块|刀|美元|天|年|个月|小时|分钟|秒|fps|FPS|TB|GB|MB|KB|K)?",
  ];
  const all = [...customParts, ...genericPatterns];
  return new RegExp(`(${all.join("|")})`, "g");
})();

function formatKeywordHtml(raw) {
  return String(raw)
    .split(KW_REGEX)
    .map((part, idx) => {
      if (!part) return "";
      const escaped = escapeHtml(part);
      return idx % 2 === 1 ? `<span class="kw">${escaped}</span>` : escaped;
    })
    .join("");
}

function fmtSec(sec) {
  const s = Math.max(0, sec || 0);
  const mins = Math.floor(s / 60);
  const rem = s - mins * 60;
  return `${mins < 10 ? "0" : ""}${mins}:${rem < 10 ? "0" : ""}${rem.toFixed(1)}`;
}

function volumePctToDb(pct) {
  // 与 HTML5 Audio.volume = pct/100 严格物理一致（20*log10(pct/100)），区间钳制 [-28dB, 0dB]
  const safePct = Math.max(4, Math.min(100, Number(pct) || 18));
  const db = 20 * Math.log10(safePct / 100);
  return Math.round(Math.max(-28, Math.min(0, db)) * 10) / 10;
}

function syncPlayState() {
  const playing = !player.paused && !player.ended;
  iconPlay.style.display = playing ? "none" : "block";
  iconPause.style.display = playing ? "block" : "none";
  toggleLabel.textContent = playing ? "暂停" : "播放";
}

function updateSubtitle() {
  const t = player.currentTime || 0;
  const dur = Number.isFinite(player.duration) && player.duration > 0 ? player.duration : PREVIEW_DURATION;
  const pct = Math.min(100, Math.max(0, (t / dur) * 100));
  scrubberFill.style.width = `${pct}%`;
  scrubber.setAttribute("aria-valuemax", dur.toFixed(1));
  scrubber.setAttribute("aria-valuenow", t.toFixed(1));
  timeInfo.textContent = `${fmtSec(t)} / ${fmtSec(dur)}`;

  const hit = SUBTITLES.find((s) => t >= s.start && t <= s.end);
  if (hit) {
    const sb = SUBTITLE_STYLES[selectedSubIdx];
    if (sb && sb.keywordHighlight) {
      subText.innerHTML = formatKeywordHtml(hit.text);
    } else {
      subText.textContent = hit.text;
    }
    subText.classList.add("visible");
  } else {
    subText.classList.remove("visible");
  }
}

function updateSummary() {
  const st = STYLES[selectedStyleIdx];
  const sb = SUBTITLE_STYLES[selectedSubIdx];
  const bg = BGM_OPTIONS[selectedBgmIdx];
  const bgText = bg ? ` / <b>${escapeHtml(bg.name)}</b>` : "";
  confirmSummary.innerHTML = `已选：<b>${escapeHtml(st.name)}</b> / <b>${escapeHtml(sb.name)}</b>${bgText}`;
}

function b64ToBlobUrl(b64, mime = "video/mp4") {
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return URL.createObjectURL(new Blob([bytes], { type: mime }));
}

const VIDEO_URLS = STYLES.map((st) => (st.videoBase64 ? b64ToBlobUrl(st.videoBase64, "video/mp4") : st.video));
const BGM_URLS = BGM_OPTIONS.map((bg) =>
  bg.audioBase64 ? b64ToBlobUrl(bg.audioBase64, bg.audioMime || "audio/mpeg") : (bg.audio || "")
);

function stopSolo() {
  if (soloPlayingIdx !== -1) {
    soloAudio.pause();
    soloAudio.currentTime = 0;
    soloPlayingIdx = -1;
  }
}

function syncBgmToVideo() {
  const url = BGM_URLS[selectedBgmIdx] || "";
  if (!url) {
    bgmSyncAudio.pause();
    return;
  }
  if (bgmSyncAudio.dataset.srcIdx !== String(selectedBgmIdx)) {
    bgmSyncAudio.src = url;
    bgmSyncAudio.dataset.srcIdx = String(selectedBgmIdx);
  }
  if (!player.paused && !player.ended) {
    try {
      if (bgmSyncAudio.duration) {
        bgmSyncAudio.currentTime = (player.currentTime || 0) % bgmSyncAudio.duration;
      }
    } catch (_) {}
    bgmSyncAudio.play().catch(() => {});
  } else {
    bgmSyncAudio.pause();
  }
}

function selectBgm(idx) {
  if (idx < 0 || idx >= BGM_OPTIONS.length) return;
  selectedBgmIdx = idx;
  stopSolo();
  const hasAudio = Boolean(BGM_URLS[idx]);
  bgmVolRow.style.display = hasAudio ? "flex" : "none";
  syncBgmToVideo();
  renderBgmOptions();
  updateSummary();
}

function toggleSolo(idx, ev) {
  ev.stopPropagation();
  const url = BGM_URLS[idx];
  if (!url) return;
  if (soloPlayingIdx === idx) {
    stopSolo();
  } else {
    player.pause();
    bgmSyncAudio.pause();
    soloAudio.src = url;
    soloAudio.currentTime = 0;
    soloPlayingIdx = idx;
    soloAudio.play().catch(() => { soloPlayingIdx = -1; renderBgmOptions(); });
  }
  renderBgmOptions();
}

function renderBgmOptions() {
  if (!BGM_OPTIONS.length) return;
  bgmList.innerHTML = "";
  BGM_OPTIONS.forEach((bg, idx) => {
    const row = document.createElement("div");
    row.className = "bgm-row" + (idx === selectedBgmIdx ? " active" : "");
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    const badgeHtml = bg.badge
      ? `<span class="badge ${bg.badge.includes("参考") ? "badge-ref" : "badge-ai"}">${escapeHtml(bg.badge)}</span>`
      : "";
    const hasAudio = Boolean(BGM_URLS[idx]);
    const isSolo = soloPlayingIdx === idx;
    const playBtnHtml = hasAudio
      ? `<button type="button" class="audition-btn ${isSolo ? "playing" : ""}" aria-label="试听 ${escapeHtml(bg.name)}" title="${isSolo ? "停止试听" : "试听纯音乐"}">
          ${isSolo
            ? '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>'
            : '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.14v14l11-7-11-7z"/></svg>'}
        </button>`
      : "";
    row.innerHTML = `
      <div class="bgm-main">
        <div class="bgm-head">
          <span class="bgm-name">${escapeHtml(bg.name)}</span>
          ${badgeHtml}
        </div>
        ${bg.desc ? `<div class="bgm-desc">${escapeHtml(bg.desc)}</div>` : ""}
      </div>
      ${playBtnHtml}
    `;
    row.onclick = () => selectBgm(idx);
    row.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectBgm(idx); } };
    const abtn = row.querySelector(".audition-btn");
    if (abtn) abtn.onclick = (e) => toggleSolo(idx, e);
    bgmList.appendChild(row);
  });
}

function selectStyle(idx, autoPlay = true) {
  if (idx < 0 || idx >= STYLES.length) return;
  selectedStyleIdx = idx;
  player.src = VIDEO_URLS[idx];
  player.load();
  player.onloadedmetadata = () => {
    player.currentTime = 0;
    updateSubtitle();
    if (autoPlay) player.play().catch(() => {});
  };
  renderOptions();
  updateSummary();
}

function selectSubStyle(idx) {
  if (idx < 0 || idx >= SUBTITLE_STYLES.length) return;
  selectedSubIdx = idx;
  const sb = SUBTITLE_STYLES[idx];
  const portraitCls = IS_PORTRAIT ? " is-portrait" : "";
  videoBox.className = `frame${portraitCls} sub-style-${sb.id}`;
  updateSubtitle();
  renderOptions();
  updateSummary();
}

function renderStyleBadge(badgeText) {
  if (!badgeText) return "";
  const cls = badgeText.includes("参考") ? "badge badge-ref" : "badge badge-ai";
  return `<span class="${cls}">${escapeHtml(badgeText)}</span>`;
}

function renderOptions() {
  styleList.innerHTML = "";
  STYLES.forEach((st, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "s-item" + (idx === selectedStyleIdx ? " active" : "");
    const swatches = (st.colors || [])
      .map((c) => `<span class="sw" style="background:${escapeHtml(c)}"></span>`)
      .join("");
    btn.innerHTML = `
      <div class="s-top">
        <span class="s-name-wrap">
          <span class="s-name">${escapeHtml(st.name)}</span>
          ${renderStyleBadge(st.badge)}
        </span>
        <span class="sws">${swatches}</span>
      </div>
      ${st.desc ? `<div class="s-desc">${escapeHtml(st.desc)}</div>` : ""}
    `;
    btn.onclick = () => selectStyle(idx, true);
    styleList.appendChild(btn);
  });

  subList.innerHTML = "";
  SUBTITLE_STYLES.forEach((sb, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sub-card" + (idx === selectedSubIdx ? " active" : "");
    const refTag = sb.badge && sb.badge.includes("参考") ? `<span class="badge badge-ref">参考</span>` : "";
    btn.innerHTML = `
      <div class="sub-card-head">
        <span class="sub-card-name">${escapeHtml(sb.name)}</span>
        ${refTag}
      </div>
      ${sb.desc ? `<div class="sub-card-desc">${escapeHtml(sb.desc)}</div>` : ""}
    `;
    btn.onclick = () => selectSubStyle(idx);
    subList.appendChild(btn);
  });
}

function togglePlay() {
  if (player.paused) player.play().catch(() => {});
  else player.pause();
}

function seekByClientX(clientX) {
  const rect = scrubber.getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  if (player.duration) {
    player.currentTime = ratio * player.duration;
    updateSubtitle();
  }
}

let dragging = false;
scrubber.addEventListener("pointerdown", (e) => {
  dragging = true;
  scrubber.setPointerCapture(e.pointerId);
  seekByClientX(e.clientX);
});
scrubber.addEventListener("pointermove", (e) => {
  if (dragging) seekByClientX(e.clientX);
});
scrubber.addEventListener("pointerup", () => { dragging = false; });

player.addEventListener("click", togglePlay);
player.addEventListener("play", () => { stopSolo(); renderBgmOptions(); syncPlayState(); syncBgmToVideo(); });
player.addEventListener("pause", () => { syncPlayState(); bgmSyncAudio.pause(); });
player.addEventListener("seeked", syncBgmToVideo);
player.addEventListener("timeupdate", updateSubtitle);
bgmVol.addEventListener("input", () => {
  const v = Number(bgmVol.value) || 20;
  bgmVolVal.textContent = `${v}%`;
  bgmSyncAudio.volume = v / 100;
});
btnToggle.onclick = togglePlay;
document.getElementById("btnRestart").onclick = () => {
  player.currentTime = 0;
  player.play().catch(() => {});
};

btnCopy.onclick = async () => {
  const st = STYLES[selectedStyleIdx];
  const sb = SUBTITLE_STYLES[selectedSubIdx];
  const bg = BGM_OPTIONS[selectedBgmIdx];
  const bgEnabled = Boolean(bg && bg.id !== "none");
  const volPct = bgEnabled ? Number(bgmVol.value || 20) : 0;
  const payload = {
    style_id: st.id,
    style_name: st.name,
    subtitle_id: sb.id,
    subtitle_name: sb.name,
    highlight_keywords: HIGHLIGHT_KEYWORDS,
    bgm_id: bg ? bg.id : "none",
    bgm_name: bg ? bg.name : "不配 BGM",
    bgm_path: bgEnabled ? (bg.audioPath || bg.audio || "") : "",
    bgm_volume: volPct,
    bgm_volume_db: bgEnabled ? volumePctToDb(volPct) : null,
  };
  const bgPart = bg
    ? (bg.id === "none" ? " + 不配 BGM" : ` + BGM「${bg.name}」（${bg.id}，音量 ${volPct}% / ${payload.bgm_volume_db}dB）`)
    : "";
  const msg = `确认渲染方案：视觉风格「${st.name}」（${st.id}）+ 字幕样式「${sb.name}」（${sb.id}）${bgPart}`;

  if (IS_LIVE_SERVER) {
    try {
      const res = await fetch("/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.ok) {
        iconCopy.style.display = "none";
        iconCheck.style.display = "block";
        copyLabel.textContent = "已确认，AI 正在渲染全片";
        btnCopy.disabled = true;
        btnCopy.style.opacity = "0.85";
        btnCopy.style.cursor = "default";
        modeHint.textContent = "已成功回传，可关闭此页面并返回对话查看进度";
        confirmSummary.innerHTML = `已提交给 AI：<b>${escapeHtml(st.name)}</b> / <b>${escapeHtml(sb.name)}</b>${bg ? ` / <b>${escapeHtml(bg.name)}</b>` : ""}`;
        return;
      }
    } catch (_) {}
  }

  let copied = false;
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(msg);
      copied = true;
    } catch (_) {}
  }
  if (!copied) {
    try {
      const ta = document.createElement("textarea");
      ta.value = msg;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-9999px";
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      copied = document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (_) {}
  }

  fallbackBox.value = msg;
  fallbackBox.style.display = "block";
  fallbackBox.focus();
  fallbackBox.select();

  iconCopy.style.display = "none";
  iconCheck.style.display = "block";
  copyLabel.textContent = copied ? "已复制，粘贴发给 AI 即可" : "已选中下方文案，按 Ctrl+C 复制";
  setTimeout(() => {
    iconCopy.style.display = "block";
    iconCheck.style.display = "none";
    copyLabel.textContent = DEFAULT_BTN_TEXT;
  }, 2600);
};

window.addEventListener("keydown", (e) => {
  if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
  if (e.code === "Space") {
    e.preventDefault();
    togglePlay();
  } else if (e.key === "r" || e.key === "R") {
    player.currentTime = 0;
    player.play().catch(() => {});
  } else if (e.key >= "1" && e.key <= "9") {
    const idx = parseInt(e.key, 10) - 1;
    if (idx < STYLES.length) selectStyle(idx, true);
  }
});

function syncSubtitleFontScale() {
  const w = videoBox ? videoBox.clientWidth : 0;
  if (!w || w <= 0) return;
  const px = Math.max(SUB_FONT_MIN_PX, Math.min(SUB_FONT_MAX_PX, w * SUB_FONT_RATIO));
  videoBox.style.setProperty("--sub-font-px", `${px.toFixed(2)}px`);
}
if (typeof ResizeObserver !== "undefined" && videoBox) {
  new ResizeObserver(syncSubtitleFontScale).observe(videoBox);
}
window.addEventListener("resize", syncSubtitleFontScale);

selectSubStyle(0);
selectStyle(0, false);
if (BGM_OPTIONS.length > 0) selectBgm(0);
syncSubtitleFontScale();
syncPlayState();
</script>
</body>
</html>
"""


def encode_preview_video_base64(video_path: Path, max_side: int = 960) -> str:
    """将预览视频按长边 <= max_side 轻量压缩（兼容横屏/竖屏/方屏）并编码为 Base64。"""
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
        tmp_path = Path(tf.name)
    scale_expr = (
        f"scale='if(gte(iw,ih),min({max_side},iw),-2)':'if(gte(iw,ih),-2,min({max_side},ih))'"
    )
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(video_path),
                "-vf", scale_expr,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "96k",
                "-movflags", "+faststart",
                str(tmp_path),
            ],
            check=True,
        )
        raw = tmp_path.read_bytes()
    except Exception:
        raw = video_path.read_bytes()
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return base64.b64encode(raw).decode("ascii")


SUPPORTED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
AUDIO_MIME_BY_EXT = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}
DEFAULT_BGM_DIR = Path(__file__).resolve().parent.parent / "assets" / "bgm"


def probe_audio_duration(audio_path: Path) -> float:
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            text=True,
        ).strip()
        return float(out)
    except Exception:
        return 0.0


def encode_preview_audio_base64(audio_path: Path, max_sec: float = 17.0) -> Tuple[str, str]:
    """
    将候选 BGM 截取前 max_sec 秒并压缩为轻量 Base64，返回 (base64_str, mime_type)。
    优先 libmp3lame，失败时回退 AAC(.m4a)，避免因缺少 libmp3lame 塞入几十 MB 原始 WAV。
    """
    fade_start = max(0.0, max_sec - 0.8)
    attempts = [
        (".mp3", "audio/mpeg", ["-c:a", "libmp3lame", "-b:a", "64k"]),
        (".m4a", "audio/mp4", ["-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart"]),
    ]
    for suffix, mime, codec_args in attempts:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(audio_path),
                    "-t", str(max_sec),
                    "-af", f"afade=t=out:st={fade_start:.2f}:d=0.8",
                    "-ar", "44100", "-ac", "2",
                    *codec_args,
                    str(tmp_path),
                ],
                check=True,
            )
            raw = tmp_path.read_bytes()
            if raw:
                return base64.b64encode(raw).decode("ascii"), mime
        except Exception:
            pass
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    fallback_mime = AUDIO_MIME_BY_EXT.get(audio_path.suffix.lower(), "audio/mpeg")
    return base64.b64encode(audio_path.read_bytes()).decode("ascii"), fallback_mime


def load_highlight_keywords(keywords_arg: str, keywords_json: str) -> List[str]:
    result: List[str] = []
    if keywords_json:
        kp = Path(keywords_json).resolve()
        if kp.exists():
            data = json.loads(kp.read_text(encoding="utf-8-sig"))
            if isinstance(data, list):
                result.extend(str(x).strip() for x in data if str(x).strip())
    if keywords_arg:
        for part in re.split(r"[,，\n]+", keywords_arg):
            s = part.strip()
            if s:
                result.append(s)
    # 去重保序
    seen = set()
    deduped: List[str] = []
    for k in result:
        if k not in seen:
            seen.add(k)
            deduped.append(k)
    return deduped


def format_mmss(sec: float) -> str:
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


def db_to_volume_pct(db: float) -> int:
    """将 FFmpeg volumeDb（基准 -18dB = 20%）反算回预览滑块百分比 [5, 50]。"""
    pct = 20.0 * (10.0 ** ((float(db) + 18.0) / 20.0))
    return max(5, min(50, int(round(pct))))


def load_motion_preset_defaults(preset_arg: str) -> Dict[str, Any]:
    """
    从 motion-preset 目录（或 motion-preset.json）自动解析：
    - 参考字幕定义（优先 ref-subtitle.json，其次从 motion-preset.json 兜底生成）
    - 参考 BGM 实体路径与初始音量百分比
    - 参考字幕底部偏移
    """
    info: Dict[str, Any] = {
        "preset_dir": None,
        "ref_sub": None,
        "ref_bgm_path": None,
        "ref_bgm_name": "参考同款 BGM",
        "init_bgm_vol": 20,
        "sub_bottom_landscape": "",
        "sub_bottom_portrait": "",
    }
    if not preset_arg:
        return info

    raw_p = Path(preset_arg).resolve()
    preset_dir = raw_p.parent if raw_p.is_file() else raw_p
    if not preset_dir.exists() or not preset_dir.is_dir():
        raise FileNotFoundError(f"找不到 motion-preset 目录：{preset_dir}")
    info["preset_dir"] = str(preset_dir)

    manifest_path = preset_dir / "motion-preset.json"
    manifest: Dict[str, Any] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))

    # 1. 参考字幕（优先 ref-subtitle.json，其次兜底从 manifest.subtitle 构建）
    ref_sub_path = preset_dir / "ref-subtitle.json"
    if ref_sub_path.exists():
        info["ref_sub"] = json.loads(ref_sub_path.read_text(encoding="utf-8-sig"))
    elif isinstance(manifest.get("subtitle"), dict):
        sub_cfg = manifest["subtitle"]
        css_parts: List[str] = []
        if sub_cfg.get("previewCss"):
            css_parts.append(str(sub_cfg["previewCss"]))
        else:
            if sub_cfg.get("containerBg"):
                css_parts.append(f"background: {sub_cfg['containerBg']};")
            if sub_cfg.get("textColor"):
                css_parts.append(f"color: {sub_cfg['textColor']};")
            if sub_cfg.get("borderRadiusPx") is not None:
                css_parts.append(f"border-radius: {sub_cfg['borderRadiusPx']}px;")
            css_parts.append("padding: 7px 22px; font-size: clamp(14px, 2.0vw, 24px);")
        info["ref_sub"] = {
            "id": f"ref-{sub_cfg.get('styleId', 'subtitle')}",
            "name": sub_cfg.get("name", "参考复刻字幕"),
            "desc": "复刻自 motion-preset 风格包",
            "badge": "参考复刻",
            "keywordHighlight": bool(sub_cfg.get("keywordHighlight") or sub_cfg.get("keywordColor")),
            "keywordColor": sub_cfg.get("keywordColor", "#facc15"),
            "css": " ".join(css_parts),
        }

    sub_cfg = manifest.get("subtitle") or {}
    if sub_cfg.get("bottomOffset"):
        info["sub_bottom_landscape"] = str(sub_cfg["bottomOffset"])
    if sub_cfg.get("portraitBottomOffset"):
        info["sub_bottom_portrait"] = str(sub_cfg["portraitBottomOffset"])

    # 2. 参考 BGM 与初始音量
    bgm_cfg = (manifest.get("audio") or {}).get("bgm") or {}
    if bgm_cfg.get("volumeDb") is not None:
        try:
            info["init_bgm_vol"] = db_to_volume_pct(float(bgm_cfg["volumeDb"]))
        except Exception:
            pass
    if bgm_cfg.get("enabled") and bgm_cfg.get("path"):
        bp = Path(str(bgm_cfg["path"]))
        if not bp.is_absolute():
            bp = (preset_dir / bp).resolve()
        if bp.exists() and bp.suffix.lower() in SUPPORTED_AUDIO_EXTS:
            info["ref_bgm_path"] = str(bp)
            info["ref_bgm_name"] = bp.stem
    if not info["ref_bgm_path"]:
        bgm_dir = preset_dir / "assets" / "bgm"
        if bgm_dir.exists() and bgm_dir.is_dir():
            files = sorted(p for p in bgm_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS)
            if files:
                info["ref_bgm_path"] = str(files[0])
                info["ref_bgm_name"] = files[0].stem

    return info


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="生成视觉风格 × 字幕样式 × BGM 交互式审片页")
    parser.add_argument("--styles-json", required=True, help="风格列表 JSON 文件路径（默认 1 套精做样片，也兼容多套）")
    parser.add_argument("--srt", default="口播字幕文件.srt", help="SRT 字幕文件路径（自动截取预览时长内字幕）")
    parser.add_argument("--duration", type=float, default=20.0, help="样片预览时长秒数（默认 20.0）")
    parser.add_argument("--keywords", default="", help="可选：当前视频关键词高亮词（逗号分隔，无业务写死）")
    parser.add_argument("--keywords-json", default="", help="可选：关键词高亮词列表 JSON 文件路径")
    parser.add_argument(
        "--motion-preset",
        default="",
        help="可选：motion-preset 预设包目录（一键自动加载其 ref-subtitle.json、assets/bgm/ 及初始音量，并置顶打标「参考复刻」）",
    )
    parser.add_argument(
        "--subtitle-styles-json",
        default="",
        help="模型按本片题材自由原创设计的候选字幕样式列表 JSON（每项含 id/name/desc/css，可选 keywordHighlight/keywordColor/keywordCss）",
    )
    parser.add_argument(
        "--ref-subtitle-json",
        default="",
        help="可选：参考视频/动效库提取的字幕样式 JSON（含 id/name/desc/css），置顶第 1 项并打标「参考复刻」",
    )
    parser.add_argument("--bgm-dir", default="", help="可选：内置/本地 BGM 目录（默认自动读取 skill 根目录下的 assets/bgm/）")
    parser.add_argument(
        "--ai-bgm",
        action="append",
        default=[],
        help="可选：大模型按本片文案用 generate_bgm.py 现场合成的定制卡点音乐（可重复传入，格式为 路径 或 显示名=路径）",
    )
    parser.add_argument("--ref-bgm", default="", help="可选：参考视频或动效库提取的 BGM 音频路径（自动置顶排第 1 位）")
    parser.add_argument("--ref-bgm-name", default="参考同款 BGM", help="参考 BGM 显示名称")
    parser.add_argument("--bgm-json", default="", help="可选：自定义 BGM 列表 JSON（若指定则覆盖目录扫描）")
    parser.add_argument("--topic", default="口播样片", help="解说题材方向标签")
    parser.add_argument("--aspect", default="16:9", help="画幅比例（默认 16:9，支持 9:16、1:1、3:4、4:3 等任意 W:H）")
    parser.add_argument("--sub-bottom", default="", help="可选：自定义字幕距底部 CSS 偏移（如 5.5%% 或 22%%）")
    parser.add_argument("--max-video-side", type=int, default=960, help="内联预览视频最大边长像素（默认 960）")
    parser.add_argument("--no-embed", action="store_true", help="不内联视频/音频 Base64，仅引用路径（默认开启内联以兼容 IDE 预览）")
    parser.add_argument("--output", default=".auto-cut-work/风格与字幕预览.html", help="输出 HTML 路径（默认 .auto-cut-work/风格与字幕预览.html）")
    args = parser.parse_args()

    preset_info = load_motion_preset_defaults(args.motion_preset)
    effective_ref_bgm = args.ref_bgm or (preset_info["ref_bgm_path"] or "")
    effective_ref_bgm_name = (
        args.ref_bgm_name
        if args.ref_bgm
        else (preset_info["ref_bgm_name"] if preset_info["ref_bgm_path"] else args.ref_bgm_name)
    )
    init_bgm_vol = int(preset_info["init_bgm_vol"])

    styles_path = Path(args.styles_json).resolve()
    if not styles_path.exists():
        raise FileNotFoundError(f"找不到风格配置文件：{styles_path}")
    styles = json.loads(styles_path.read_text(encoding="utf-8-sig"))

    if not args.no_embed:
        base_dir = styles_path.parent
        for st in styles:
            vp = Path(st["video"])
            if not vp.is_absolute():
                vp = (base_dir / vp).resolve()
            if vp.exists():
                st["videoBase64"] = encode_preview_video_base64(vp, max_side=args.max_video_side)

    audio_preview_sec = max(22.0, args.duration + 2.0)
    bgm_options: List[Dict[str, Any]] = []
    if args.bgm_json:
        bgm_path = Path(args.bgm_json).resolve()
        if bgm_path.exists():
            raw_bgms = json.loads(bgm_path.read_text(encoding="utf-8-sig"))
            bgm_base = bgm_path.parent
            for bg in raw_bgms:
                item = dict(bg)
                if item.get("audio"):
                    ap = Path(item["audio"])
                    if not ap.is_absolute():
                        ap = (bgm_base / ap).resolve()
                    item["audioPath"] = str(ap)
                    if not args.no_embed and ap.exists():
                        b64, mime = encode_preview_audio_base64(ap, max_sec=audio_preview_sec)
                        item["audioBase64"] = b64
                        item["audioMime"] = mime
                bgm_options.append(item)
    else:
        if effective_ref_bgm:
            ref_ap = Path(effective_ref_bgm).resolve()
            if ref_ap.exists() and ref_ap.suffix.lower() in SUPPORTED_AUDIO_EXTS:
                dur = probe_audio_duration(ref_ap)
                item: Dict[str, Any] = {
                    "id": "ref-bgm",
                    "name": effective_ref_bgm_name,
                    "badge": "参考复刻",
                    "desc": f"参考配乐 · {int(round(dur))}s" if dur > 0 else "参考配乐",
                    "audio": str(ref_ap),
                    "audioPath": str(ref_ap),
                }
                if not args.no_embed:
                    b64, mime = encode_preview_audio_base64(ref_ap, max_sec=audio_preview_sec)
                    item["audioBase64"] = b64
                    item["audioMime"] = mime
                bgm_options.append(item)

        # 大模型根据本片文案现场合成的定制卡点 BGM（排在参考之后、内置默认之前）
        for ai_idx, raw_spec in enumerate(args.ai_bgm or [], 1):
            spec = str(raw_spec).strip()
            if not spec:
                continue
            if "=" in spec and not Path(spec).exists():
                custom_name, raw_audio = spec.split("=", 1)
                custom_name = custom_name.strip()
                ai_ap = Path(raw_audio.strip()).resolve()
            else:
                ai_ap = Path(spec).resolve()
                custom_name = ai_ap.stem
            if ai_ap.exists() and ai_ap.suffix.lower() in SUPPORTED_AUDIO_EXTS:
                dur = probe_audio_duration(ai_ap)
                bpm_tag = ""
                beats_file = ai_ap.with_suffix(".beats.json")
                if beats_file.exists():
                    try:
                        bmeta = json.loads(beats_file.read_text(encoding="utf-8-sig"))
                        if bmeta.get("bpm"):
                            bpm_tag = f" · {int(round(float(bmeta['bpm'])))} BPM"
                        if not custom_name and bmeta.get("title"):
                            custom_name = str(bmeta["title"])
                    except Exception:
                        pass
                item = {
                    "id": f"ai-bgm-{ai_idx}",
                    "name": custom_name or f"AI 定制卡点 {ai_idx}",
                    "badge": "AI 定制卡点",
                    "desc": f"按本片文案定制{bpm_tag}" + (f" · {int(round(dur))}s" if dur > 0 else ""),
                    "audio": str(ai_ap),
                    "audioPath": str(ai_ap),
                }
                if not args.no_embed:
                    b64, mime = encode_preview_audio_base64(ai_ap, max_sec=audio_preview_sec)
                    item["audioBase64"] = b64
                    item["audioMime"] = mime
                bgm_options.append(item)

        scan_dir = Path(args.bgm_dir).resolve() if args.bgm_dir else DEFAULT_BGM_DIR
        if scan_dir.exists() and scan_dir.is_dir():
            audio_files = sorted(
                p for p in scan_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS
            )
            for idx, ap in enumerate(audio_files, 1):
                dur = probe_audio_duration(ap)
                item = {
                    "id": f"builtin-bgm-{idx}",
                    "name": ap.stem,
                    "badge": "内置默认",
                    "desc": f"内置纯音乐 · {int(round(dur))}s" if dur > 0 else "内置纯音乐",
                    "audio": str(ap),
                    "audioPath": str(ap),
                }
                if not args.no_embed:
                    b64, mime = encode_preview_audio_base64(ap, max_sec=audio_preview_sec)
                    item["audioBase64"] = b64
                    item["audioMime"] = mime
                bgm_options.append(item)

    if bgm_options:
        no_bgm = {
            "id": "none",
            "name": "不配 BGM",
            "badge": "纯人声",
            "desc": "仅保留人声与转场音效",
            "audio": "",
            "audioPath": "",
        }
        if "参考" in str(bgm_options[0].get("badge", "")):
            bgm_options = [bgm_options[0], no_bgm] + bgm_options[1:]
        else:
            bgm_options = [no_bgm] + bgm_options

    sub_styles: List[Dict[str, Any]] = []
    if args.subtitle_styles_json:
        loaded = json.loads(Path(args.subtitle_styles_json).resolve().read_text(encoding="utf-8-sig"))
        if isinstance(loaded, list):
            sub_styles = [dict(x) for x in loaded if isinstance(x, dict)]

    ref_sub_obj: Dict[str, Any] | None = None
    if args.ref_subtitle_json:
        ref_sub_obj = json.loads(Path(args.ref_subtitle_json).resolve().read_text(encoding="utf-8-sig"))
    elif preset_info["ref_sub"] is not None:
        ref_sub_obj = dict(preset_info["ref_sub"])

    if ref_sub_obj:
        existing_ids = {s.get("id") for s in sub_styles}
        ref_id = str(ref_sub_obj.get("id") or "ref-subtitle")
        if ref_id in existing_ids:
            ref_id = f"ref-{ref_id}"
        ref_sub_obj["id"] = ref_id
        ref_sub_obj.setdefault("badge", "参考复刻")
        sub_styles = [ref_sub_obj] + sub_styles

    if not sub_styles:
        sub_styles = [dict(MINIMAL_FALLBACK_SUBTITLE)]

    # 动态生成所有候选字幕的 CSS（零预设、零限制，同时自动等比收敛 1080p 级超大 padding 防预览框显肥）
    aspect_css, aspect_val = parse_aspect_ratio(args.aspect)
    is_portrait = aspect_val < 0.85

    def _normalize_preview_css(raw_css: str) -> str:
        scale = 0.42 if is_portrait else 0.55

        # 彻底剥离候选样式中的 font-size（避免任何兼容回退导致 1080p 的 34px/35px 在窄预览框里爆成巨字）
        cleaned = re.sub(r"(?:^|(?<=;))\s*font-size\s*:[^;]+;?", "", raw_css, flags=re.IGNORECASE)

        def _shrink_padding(m: re.Match[str]) -> str:
            vals = m.group(1)

            def _px(pm: re.Match[str]) -> str:
                v = float(pm.group(1))
                return f"{max(2, round(v * scale))}px" if v > 8 else pm.group(0)

            return "padding:" + re.sub(r"(\d+(?:\.\d+)?)px", _px, vals)

        def _shrink_stroke(m: re.Match[str]) -> str:
            val = float(m.group(1))
            rest = m.group(2)
            scaled = max(0.5, round(val * scale, 2))
            return f"-webkit-text-stroke: {scaled}px{rest}"

        cleaned = re.sub(r"padding\s*:\s*([^;]+)", _shrink_padding, cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(
            r"-webkit-text-stroke\s*:\s*(\d+(?:\.\d+)?)px([^;]*)",
            _shrink_stroke,
            cleaned,
            flags=re.IGNORECASE,
        )
        return cleaned.strip()

    css_blocks: List[str] = []
    for idx, sb in enumerate(sub_styles, start=1):
        sid = re.sub(r"[^A-Za-z0-9_-]", "-", str(sb.get("id") or f"sub-{idx}")).strip("-") or f"sub-{idx}"
        sb["id"] = sid
        if sb.get("css"):
            css_blocks.append(f".sub-style-{sid} .sub-text {{ {_normalize_preview_css(str(sb['css']))} }}")
        if sb.get("keywordHighlight"):
            if sb.get("keywordCss"):
                css_blocks.append(f".sub-style-{sid} .kw {{ {sb['keywordCss']} }}")
            else:
                kw_color = sb.get("keywordColor", "#facc15")
                css_blocks.append(
                    f".sub-style-{sid} .kw {{ color: {kw_color}; font-size: 1.08em; font-weight: 900; padding: 0 2px; }}"
                )
    dynamic_sub_css = "\n  ".join(css_blocks)

    subtitles = load_srt_preview(Path(args.srt).resolve(), max_sec=args.duration + 0.5)
    keywords = load_highlight_keywords(args.keywords, args.keywords_json)

    if args.sub_bottom.strip():
        sub_bottom = args.sub_bottom.strip()
    elif is_portrait and preset_info["sub_bottom_portrait"]:
        sub_bottom = preset_info["sub_bottom_portrait"]
    elif not is_portrait and preset_info["sub_bottom_landscape"]:
        sub_bottom = preset_info["sub_bottom_landscape"]
    else:
        # 竖屏（高明显大于宽）避开底部 20% 平台遮挡区，横屏/方屏保持 5.5%
        sub_bottom = "22%" if is_portrait else "5.5%"
    if is_portrait:
        frame_width = "auto"
        frame_height = "min(74vh, 760px)"
        frame_max_width = "100%"
        frame_radius = "30px"
        frame_shadow = "0 26px 60px rgba(15, 23, 34, 0.28)"
        sub_base_font = "14px"
        sub_fallback_font = "14px"
        sub_font_ratio = "0.033"
        sub_font_min_px = "12"
        sub_font_max_px = "18"
        sub_layer_padding = "0 12% 0 6%"
    elif aspect_val < 1.25:
        frame_width = "100%"
        frame_height = "auto"
        frame_max_width = "680px"
        frame_radius = "14px"
        frame_shadow = "0 24px 56px rgba(19, 32, 44, 0.16), 0 0 0 1px rgba(19, 32, 44, 0.1)"
        sub_base_font = "18px"
        sub_fallback_font = "18px"
        sub_font_ratio = "0.033"
        sub_font_min_px = "13"
        sub_font_max_px = "22"
        sub_layer_padding = "0 6%"
    else:
        frame_width = "100%"
        frame_height = "auto"
        frame_max_width = "980px"
        frame_radius = "14px"
        frame_shadow = "0 24px 56px rgba(19, 32, 44, 0.16), 0 0 0 1px rgba(19, 32, 44, 0.1)"
        sub_base_font = "17px"
        sub_fallback_font = "17px"
        sub_font_ratio = "0.0186"
        sub_font_min_px = "13"
        sub_font_max_px = "22"
        sub_layer_padding = "0 6%"

    html_out = (
        HTML_TEMPLATE.replace("__ASPECT_RATIO__", aspect_css)
        .replace("__FRAME_WIDTH__", frame_width)
        .replace("__FRAME_HEIGHT__", frame_height)
        .replace("__FRAME_MAX_WIDTH__", frame_max_width)
        .replace("__FRAME_RADIUS__", frame_radius)
        .replace("__FRAME_SHADOW__", frame_shadow)
        .replace("__SUB_BASE_FONT__", sub_base_font)
        .replace("__SUB_FALLBACK_FONT__", sub_fallback_font)
        .replace("__SUB_FONT_RATIO__", sub_font_ratio)
        .replace("__SUB_FONT_MIN_PX__", sub_font_min_px)
        .replace("__SUB_FONT_MAX_PX__", sub_font_max_px)
        .replace("__SUB_LAYER_PADDING__", sub_layer_padding)
        .replace("__IS_PORTRAIT__", "true" if is_portrait else "false")
        .replace("__SUB_BOTTOM__", sub_bottom)
        .replace("__INIT_BGM_VOL__", str(init_bgm_vol))
        .replace("__DYNAMIC_SUB_CSS__", dynamic_sub_css)
        .replace("__TOPIC_DIRECTION__", html_lib.escape(args.topic))
        .replace("__PREVIEW_DURATION__", f"{args.duration:g}")
        .replace("__PREVIEW_DURATION_FMT__", format_mmss(args.duration))
        .replace("__STYLES_JSON__", safe_json_for_script(styles))
        .replace("__SUB_STYLES_JSON__", safe_json_for_script(sub_styles))
        .replace("__SUBTITLES_JSON__", safe_json_for_script(subtitles))
        .replace("__BGM_JSON__", safe_json_for_script(bgm_options))
        .replace("__KEYWORDS_JSON__", safe_json_for_script(keywords))
    )

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")
    print(
        json.dumps(
            {
                "output_html": str(out_path),
                "aspect": args.aspect,
                "preview_duration_sec": args.duration,
                "motion_preset_loaded": preset_info["preset_dir"],
                "init_bgm_vol_pct": init_bgm_vol,
                "styles_count": len(styles),
                "subtitle_styles_count": len(sub_styles),
                "bgm_options_count": len(bgm_options),
                "highlight_keywords_count": len(keywords),
                "preview_subtitles_count": len(subtitles),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
