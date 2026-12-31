---
name: auto-cut
description: >-
  Use when the user wants to automatically edit a talking-head or voiceover video
  (口播视频自动剪辑), remove pauses/stutters/mistakes/repetitions, extract Chinese SRT
  subtitles with Whisper, match local or royalty-free B-roll assets to timestamps,
  and render polished horizontal (16:9) or vertical (9:16) videos with motion graphics
  and Remotion.
---

# 自动口播视频剪辑工作流（Auto Cut Video）

将原始口播视频全自动落地为高质感动效成片：**口播精剪 → 字幕提取与校对 → 20 秒精做样片（选字幕/BGM）→ 正式渲染成片**。

> **四条核心原则**：
> 1. **用户指令最高优先**：用户显式指定的画幅、头像动线、节奏、风格、音频需求永远覆盖默认规则；若当前目录**已有**精剪口播视频和字幕文件，直接跳过前两步进入第 3 步。
> 2. **用大白话分步透明汇报**：对外不堆砌内部技术名词，每进入一步开头加粗标注 `**【第 X/4 步：...】**`，关键节点（精剪定稿 / 字幕核对 / 20 秒样片确认）等用户拍板再继续（用户要求直出则直接渲染）。
> 3. **严禁覆盖历史版本**：精剪与成片输出重名时自动递增 `-1`、`-2`，绝不覆盖用户已看过的版本。
> 4. **根目录零污染（强约束）**：当前素材目录**只允许输出 4 类用户交付物**——`精剪口播-video.mp4`、`口播字幕文件.srt`、`最终成片-video.mp4` 以及用户明确要求沉淀的 `motion-preset*/`。**所有执行过程产生的中间/临时文件**（词级 JSON、切分方案、草稿音频、分镜 `storyboard.json`、预览配置/样片/HTML/选型回传、AI BGM 乐谱与中间音轨、SFX JSON、Remotion 工程、网格与质检抽帧等）**一律统一放进隐藏目录 `.auto-cut-work/`，绝不散落污染用户素材目录！**

---

## 前置：静默环境自检

开工前运行 `python scripts/check_env.py`：全部就绪直接开工；缺依赖（FFmpeg / Whisper `medium` / Node.js）时**严禁私自下载**，用大白话说明并征得同意后再装。

---

## 第 1 步：口播精剪（已有精剪视频则跳过）

> 开头加粗：**`【第 1/4 步：口播精剪】`**

1. **词级转写**：`python scripts/extract_srt.py --input <原视频> --output .auto-cut-work/raw_transcript.srt --words-json .auto-cut-work/raw_words.json --prompt ""`
2. **精准剔除**：通读词级时间戳（有口播稿则作对照，无稿直接按语义），剔除长停顿、卡壳语气词、**无停顿紧邻口误**、**同义整句/半句重录（删前留后）**，严禁留残字或吞字，输出 `.auto-cut-work/keep_segments.json`。
3. **音频草稿复听**：运行 `python scripts/rough_cut.py --input <原视频> --segments .auto-cut-work/keep_segments.json --audio-only`，用 `read_file` 完整听完 `.auto-cut-work/rough_cut_draft.mp3`，确认无漏剪、无截字、首尾自然。
4. **渲染精剪版**：`python scripts/rough_cut.py --input <原视频> --segments .auto-cut-work/keep_segments.json`（自动波形吸附防吞字、淡入淡出防爆音、人声音量提亮与按需降噪），输出 `精剪口播-video.mp4` 到当前目录，交付试看确认。

---

## 第 2 步：提取与校对字幕（已有字幕文件则跳过）

> 开头加粗：**`【第 2/4 步：提取与校对字幕】`**

1. 运行 `python scripts/extract_srt.py --input <定稿精剪视频> --output 口播字幕文件.srt --words-json .auto-cut-work/口播字幕词级.json`（默认 Whisper `medium` 词级断句）。
2. 通读字幕：繁转简、纠错英文/专有名词与同音错别字后写回文件。
3. 用 Markdown 表格（`时间段 | 原识别 | 已纠正 | 修改说明`）汇报修改，等待用户确认。

---

## 第 3 步：20 秒精做样片（选字幕与 BGM）

> 开头加粗：**`【第 3/4 步：20 秒精做样片】`**
>
> 工程实现、动效写法与音效/配乐参考：
> - [references/visual-rules-and-remotion.md](./references/visual-rules-and-remotion.md)
> - [references/storyboard-schema.md](./references/storyboard-schema.md)
> - [references/sfx-guide.md](./references/sfx-guide.md) / [references/bgm-guide.md](./references/bgm-guide.md)

### 核心创作与工程准则（充分释放 Remotion 能力，拒绝死板套路）

> **最高创作原则**：在动手写代码前，先深度吃透整篇口播文案的语义、情绪起伏与全部素材内容，**最大限度发挥 Remotion（React / SVG / CSS 3D / 物理缓动 / 遮罩 / 镜头运镜 / 排版动力学等）的全部表现力**，为本片量身打造最惊艳、最契合内容气质的视觉与动效方案。除下方几条硬性技术底线外，**不设任何固定的排版、转场、头像动线、引导形态或动效套路限制**。

1. **视频素材必须真实动态播放（严禁转成静图）**：
   - 用户提供的操作录屏、实拍视频等素材，**必须用 `<OffthreadVideo>` 真实播放**，按口播词级时间轴精准对齐、按需变速或短暂定格；**绝对禁止为了省事把视频抽帧做成静态图当 PPT 播**。
2. **双轨精准定位与动效干净退场（技术底线）**：
   - **双轨覆盖、形态完全自由**：凡是文案中说到的**交互/操作事件**（`clicks`）以及文案重点强调或解释的**素材关键内容**（`highlights`），只要在图片或视频素材中真实出现，都必须精准定位并引导观众视线。拒绝机械套用单一惯性样式，每支视频应结合自身题材与美学气质自由设计引导语言，同一支视频内也可按不同语义层次灵活变化，不限形态。
   - **严禁旧动效滞留打架**：任何局部提示、标注或同一视觉区域的前后交替动效，都应在下一个触发前或画面切换前干净退场（可配合 `resolveExclusiveWindow` 硬截断），杜绝新旧叠压残留。
   - **严禁盲估与错帧**：严禁在转场动画/白屏/错误页面上打点、严禁把定位挂在带 `objectFit: contain/cover` 黑边或裁切的外部容器上；渲染前走完精准定位闭环：**时间轴找准稳定帧 → `locate_frames.py` 精细网格/局部放大测量 → `validate_storyboard.py` 校验 → `locate_frames.py --verify-storyboard` 十字准星回绘原图并 `read_file` 肉眼核验通过**，再用 `<MediaStage>` + `<MediaAnchor>` / `<MediaHighlight>` 渲染（详见 [visual-rules-and-remotion.md](./references/visual-rules-and-remotion.md)）。
3. **词级口播同步节奏：音画同频，拒绝“死界面”**：
   - 读取 `.auto-cut-work/口播字幕词级.json` 中的词级时间戳，让每一个关键视觉变化都紧贴口播语义与情绪推进——严禁在场景刚开场就把整段话提到的所有要素一次性提前全弹完、随后画面僵死干等口播说完。
   - 具体表现手法完全开放，由模型结合文案与风格自由发挥；缺乏画面素材的段落，充分发挥 Remotion 原生动态视觉/信息图/排版动效，或搭配无版权高清素材与官方真实图标。
4. **画幅贴合内容，主体清晰易读**：
   - 默认横屏 `16:9`，用户指定画幅优先；若核心素材以**手机竖屏录屏**为主且用户未强求横屏，主动推荐并采用**竖屏 `9:16`**。
   - 核心画面必须清晰占主体、不被无意义的装饰或文字挤压成看不清的小块。
5. **人物出镜编排（仅守单路视频源底线）**：
   - 出镜口播时，全片只挂载**唯一一路人像视频源**平滑驱动（杜绝双路叠层闪帧或双音轨），不遮挡核心画面与字幕。
   - 至于出镜的缩放、移位、切大、隐去、形状与出现时机，不设固定次数或秒数套路，完全由模型顺应口播情绪与构图重心自由导演（用户有明确指令则优先服从）。
6. **风格策略：只精做最合适的一套**：
   - **有参考视频或 `motion-preset*`**：按参考的配色、排版、动效与节奏 1:1 复刻（严禁挪用参考视频原画面；`motion-preset*` 原目录只读）。
   - **无参考**：不套固定模板，把 100% 创作精力集中打磨出**最契合本片气质的唯一一套高水准视觉方案**；严禁在用户未提供参考时臆造“参考/呼应上一期风格”或照搬旧素材封面画风。

### 生成前 20 秒预览页（保留字幕演示 + BGM 选型）

1. 复制 `templates/remotion-starter/` 到 `.auto-cut-work/remotion/`，结合 `.auto-cut-work/口播字幕词级.json` 与全部素材编写动效工程与 `.auto-cut-work/storyboard.json`，同步用 `scripts/sfx/render_sfx.py` 生成贴合动作的轻音效（`.auto-cut-work/remotion/public/sfx_mix.wav`，音量 `0.30~0.42` 不抢人声）。
2. 仅渲染**前 20 秒的 1 套精做样片**到 `.auto-cut-work/preview-style-1.mp4`（`hideSubtitle: true`，由预览页实时叠加字幕；例如 `30fps` 用 `--frames=0-599`），确保样片带完整原声。
3. 原创 **3 款差异化且轻盈精致的字幕样式**写入 `.auto-cut-work/preview_subtitles.json`（竖屏字号克制在 32～36px、优先单行、严禁两行大字套巨型厚重黑药丸；有参考字幕则置顶第 1 位 + 2 款原创），并按需用 `scripts/generate_bgm.py` 合成 1 首定制卡点 BGM（输出到 `.auto-cut-work/bgm_ai_1.mp3`），运行：
   ```bash
   python scripts/build_preview_html.py \
     --styles-json .auto-cut-work/preview_styles.json \
     --subtitle-styles-json .auto-cut-work/preview_subtitles.json \
     --srt 口播字幕文件.srt \
     --topic "<解说方向>" \
     --aspect <实际画幅> \
     --ai-bgm "<定制曲名>=.auto-cut-work/bgm_ai_1.mp3" \
     --keywords "<本片关键词>" \
     --duration 20 \
     --output .auto-cut-work/风格与字幕预览.html
   ```
4. 抽几帧快速自检画面无遮挡、无裁切、无乱码后，后台启动 `python scripts/serve_preview.py --html .auto-cut-work/风格与字幕预览.html --out .auto-cut-work/preview_selection.json`，明确提供**浏览器可点网址**（一键确认回传）和备选离线文件 `.auto-cut-work/风格与字幕预览.html`，等用户拍板字幕和 BGM（或提出画面修改意见）。

---

## 第 4 步：正式渲染全片

> 开头加粗：**`【第 4/4 步：正式渲染成片】`**

1. **所见即所得，全片同等高水准**：将用户选定的字幕与 BGM 写入配置（`hideSubtitle: false`），把用户选中的那款字幕样式（文字色、描边/阴影、底色、圆角、关键词高亮色）**1:1 精确还原**到 `SubtitleBar`，渲染完整全片。**严禁预览与成片字幕走样，严禁前 20 秒精做、20 秒后退化成死板 PPT**。
2. **音频与封装**：
   - 确认口播人声响亮清晰无明显底噪（必要时用 FFmpeg 温和增益/降噪）；
   - 启用 BGM 时按 `bgm_path` 与 `bgm_volume_db`（默认 `-18dB`）执行 FFmpeg 人声闪避混音；
   - 输出 **`最终成片-video.mp4`**（重名递增 `-1`、`-2`），强制 `H.264 (libx264) + AAC + yuv420p`。
3. **抽帧验收再交付**：用 `scripts/check_render_frames.py --video 最终成片-video.mp4 --storyboard .auto-cut-work/storyboard.json --contact-sheet`（以及 `--only-targets` 专项抽检全部点击/标注触发帧）肉眼核验全片核心片段与**每一个定位落点**（无画面卡死、无字幕越界、无标注/点击错位、无乱码），发现任何偏差直接修坐标重渲后再交付。交付前确认根目录整洁，无临时文件外泄。
4. **按需沉淀风格包**：交付成片后询问用户是否满意；仅在用户明确表示希望沉淀复用时，再生成独立的 `motion-preset/` 目录（见 `references/storyboard-schema.md`）。
