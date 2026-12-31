# 短视频卡点音乐自主作曲指南（`scripts/generate_bgm.py`）

短视频最抓人、最能拉升完播率的是**节奏鲜明、拍点利落、律动感强的卡点音乐**。
本引擎基于纯 Python 标准库 + FFmpeg（零额外依赖），支持大模型先读懂当前口播的**文案内容、题材类别、口播口吻与视觉风格**，**不预设固定风格模板**，自主作曲输出 `bgm_score.json` 并实时合成为温暖耐听、专门避让人声中频（`1.2kHz~3.5kHz`）的无缝循环立体声卡点 BGM（同时产出 `.beats.json` 精确节拍表）。

---

## 1. 创作原则（不管什么风格，都要往“卡点音乐”靠）

- **节拍骨架要利落**：明确 16 步鼓组与反拍卡点（`kick` 底鼓 + `snare`/`clap`/`rim` 反拍 + `hihat` 推进），避免软绵绵无拍点的纯氛围长音。
- **善用停顿留白制造卡点爽感**：通过 `break_bars`（如第 4 或第 8 小节末尾 1 拍停顿留白），让下一小节第 1 拍重鼓砸入，天然形成画面切换与情绪爆发点。
- **按文案类别与口吻自由设计音乐情绪**：调式（大调/小调/五声/爵士等）、BPM 速度（建议 `92~132`）、`swing` 摇摆感、和弦切分密度、弹拨旋律与 `warmth` 温暖度全部由模型贴合本片文案自由决策，不写死任何曲风。

---

## 2. `bgm_score.json` 乐谱结构

```json
{
  "title": "<本片定制卡点音乐名称>",
  "mood": "<契合文案的情绪描述>",
  "bpm": 116,
  "swing": 0.08,
  "bars": 8,
  "warmth": 0.72,
  "punch": 0.78,
  "snare_style": "clap",
  "break_bars": [4, 8],
  "break_from_step": 12,
  "mix": {
    "kick": 1.0,
    "snare": 0.9,
    "hihat": 0.7,
    "bass": 0.95,
    "chords": 0.82,
    "pluck": 0.72,
    "pad": 0.25
  },
  "drums": {
    "kick":     "X.....x.X...x...",
    "snare":    "....X.......X...",
    "hihat":    "x.o.x.o.x.o.x.o.",
    "open_hat": "..............o."
  },
  "bass_rhythm":  "X.....x.X..x....",
  "chord_rhythm": "X..x..x...x...x.",
  "chords": [
    ["A3", "C4", "E4", "G4"],
    ["F3", "A3", "C4", "E4"],
    ["C4", "E4", "G4", "B4"],
    ["G3", "B3", "D4", "F4"]
  ],
  "bass_notes": ["A2", "F2", "C2", "G2"],
  "melody": [
    ["E5", "-", "-", "G5", "-", "-", "A5", "-", "-", "G5", "-", "-", "E5", "-", "D5", "-"],
    ["C5", "-", "-", "E5", "-", "-", "G5", "-", "-", "E5", "-", "-", "D5", "-", "-", "-"]
  ]
}
```
- `drums` / `bass_rhythm` / `chord_rhythm` 均为 16 步字符串（1 小节 16 个 16 分音符）：`X` 重音、`x` 标准、`o` 轻音、`.` 休止。
- `snare_style` 支持 `clap`（拍手）、`snare`（军鼓）、`rim`（利落边击）。

---

## 3. 合成并接入第 3 步 20 秒预览页

```bash
# 1. 现场合成定制卡点 BGM（5 秒内产出无缝循环 MP3 + .beats.json 节拍表，统一放进 .auto-cut-work/）
python scripts/generate_bgm.py .auto-cut-work/bgm_score_1.json --out .auto-cut-work/bgm_ai_1.mp3

# 2. 通过 --ai-bgm 接入 20 秒预览页，与默认 3 首内置 BGM 及「不配 BGM」同屏试听混音
python scripts/build_preview_html.py \
  --styles-json .auto-cut-work/preview_styles.json \
  --subtitle-styles-json .auto-cut-work/preview_subtitles.json \
  --srt 口播字幕文件.srt \
  --ai-bgm "<定制曲名>=.auto-cut-work/bgm_ai_1.mp3" \
  --duration 20 \
  --output .auto-cut-work/风格与字幕预览.html
```
