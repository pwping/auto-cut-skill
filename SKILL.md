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

本 Skill 将原始口播视频全自动落地为高清成片：**口播精剪 → 字幕提取与校对 → 15 秒样片选风格 → 正式渲染成片**。默认输出**横屏 16:9（1920×1080，帧率匹配原片，无法探测时默认 30fps）**，支持用户通过提示词自由覆盖画幅（16:9 / 9:16 / 1:1 / 3:4 / 4:3 等）、帧率、人物头像（PiP）开关/位置/形状/大小、BGM 与动效风格。

> **三条最高优先级铁律**：
> 1. **4 步透明导航 · 严禁对用户说内部术语**：
>    - 对外汇报绝不出现“阶段 0/1/2/3A/3B”等内部编号，也不要堆砌 `Whisper`、`Remotion`、`storyboard.json`、`validate_storyboard.py` 等技术名词（仅在缺依赖请用户同意安装时用大白话说明）。
>    - 任务开场先用轻松清晰的语言告知用户共 **4 步**、每步都会先确认再继续：
>      > 收到！本次自动剪辑一共分 **4 步**，每一步都会先请你确认满意再往下走：
>      > - **第 1 步：口播精剪** — 自动剪掉卡壳、长停顿、口误和重复废话，先出精剪版给你试看定稿
>      > - **第 2 步：提取与校对字幕** — 自动生成精准字幕并帮你纠错专有名词，核对无误后再开始做画面
>      > - **第 3 步：15 秒样片选风格** — 先做前 15 秒可视化样片，让你亲自挑选喜欢的视觉风格、字幕样式和背景音乐
>      > - **第 4 步：正式渲染成片** — 按你拍板的方案渲染完整高清成片，你看完满意后再按需保存风格包，方便下次一键复刻
>    - 每进入一步，回复**第一行必须加粗标注**：`**【第 1/4 步：口播精剪】**` / `**【第 2/4 步：提取与校对字幕】**` / `**【第 3/4 步：15 秒样片选风格】**` / `**【第 4/4 步：正式渲染成片】**`。
> 2. **风格与动效裁决优先级**：
>    - **① 用户本次提示词显式指令** > **② 参考视频中用户指定的维度** > **③ 用户动效库 / `motion-preset`** > **④ Skill 默认规范与 AI 原创**。
>    - 任务启动时解析上述配置并写入 `storyboard.json`（`userOverrides` / `referenceStyle` / `motionLibrary`，同步落位顶层 `aspectRatio`、`width`、`height`、`fps`、`pip`）及 `剪辑分镜表.md` 头部。
> 3. **三处默认确认硬卡点**：① 确认第 1 步精剪定稿 → ② 确认第 2 步字幕无误 → ③ 确认第 3 步 15 秒预览选型后再渲染全片（若用户明确要求一次性直出，按用户指令优先）；**严禁覆盖用户已看过的历史精剪版本**。

---

## 前置准备：静默环境自检（缺依赖才提示）

开工前先运行：

```bash
python scripts/check_env.py
```

- **全部就绪**（`ffmpeg`、Whisper、`node`/`npm`）：直接发出“4 步总览 + `**【第 1/4 步：口播精剪】**`”并开工。
- **存在缺失组件**：**严禁擅自后台下载**，用大白话说明缺失项并征得同意后一次性装齐：
  - **FFmpeg**（音视频剪辑引擎）：开源免费、本地运行，约 100MB。
  - **Whisper（`medium` 模型）**（本地离线语音识别引擎，仅推荐并提示 `medium`，不推荐其他型号）：开源免费、**完全本地离线运行（视频绝不上传云端）**，首次下载约 1.5GB 永久离线复用；向用户说明选择 `medium` 的中文处理优势——它是中文口播的均衡主力模型，对普通话、中英混杂以及停顿/口误切分的识别很稳，同时在无独显的普通电脑上也能流畅运行，兼顾精度与速度。
  - **Node.js / 视频渲染依赖**（用于第 3/4 步画面动效与排版渲染）：开源免费、本地运行，安装包约 30MB，首次初始化依赖约 200～300MB。

---

## 第 1 步：口播精剪与试看定稿

> 回复开头加粗：**`【第 1/4 步：口播精剪】`**

**核心任务**：使用本地 **FFmpeg + Whisper `medium`** 把原始口播视频剪干净，做到**内容零错重、听感自然、不吞字、不留残字、音画同步**。

**必须剪掉的两类口播瑕疵（严禁只剪长停顿而放过内容错重）**：
1. **显性停顿与杂音**：片头开讲前空白、片尾多余静默、句间过长思考停顿、明显吸气/清嗓/咳嗽/翻稿空档、卡顿时的无意义语气词（“呃、嗯、啊、那个”等）。
2. **隐性内容错重（最容易漏网，必须逐句排查）**：
   - **无停顿的紧邻口误改口**：说错字/词后立刻改口重说（如“错词，正确词”紧挨着出现），即使中间几乎没有停顿，也必须按词边界精确抠除错词；
   - **同义整句/半句连续重录**：前一遍念错或觉得不顺而紧接着把同义整句/半句重说一遍，即使紧挨着、中间无停顿，也**默认删前留后、只保留最后一遍**（口播者只有最后一遍说满意了才会继续往下讲）；
   - **半截话改口重启**：中途说一半换说法重来（如“你可以……我们直接……”）。

**执行步骤（词级精准定位 + 复听闭环）**：
1. **词级转写（必开 `--words-json` 且关闭流畅美颜提示词）**：
   ```bash
   python scripts/extract_srt.py --input <原始视频路径> --output .raw_transcript.srt --words-json .raw_words.json --prompt ""
   ```
   - `--prompt ""` 用于防止 Whisper 自动“美颜”吞掉口误；**所有剪辑切点必须从 `.raw_words.json` 的词级时间戳精确读取，严禁仅凭句级 `.srt` 估算切点或用纯静音阈值脚本代替语义审阅**。
2. **逐句审阅（兼容有/无口播稿）并生成 `keep_segments.json`**：
   - **有参考口播稿时**（用户提供或当前目录存在口播稿文件）：将其作为**语义对照锚点**，允许口播自然口语化与合理补充（不要求 100% 逐字还原），逐段对齐抓出偏离原意的口误、改口半句与重复录制段落；
   - **无口播稿时**（正常场景，**无需向用户索要口播稿**）：直接通读完整词级转写，结合上下文语义连贯性，主动抓出紧邻改口错词、同义整句/半句连续重录、半截话重启与卡壳废词。
   - 两种场景都需先梳理清晰的**剔除清单（时间戳 + 原文 + 剔除原因）**，再输出保留区间 `keep_segments.json`（`[{"start": 1.25, "end": 8.60, "reason": "正常口播"}, ...]`）。
   - **防残字红线**：删除废句/重录句时，必须把废句的首尾词完整划入剔除区间，绝不能在切口残留前一句废话末尾的残字或下一句废话开头的半个字。
3. **秒出纯音频草稿并完整复听自检（渲染高清视频前必做）**：
   ```bash
   python scripts/rough_cut.py --input <原始视频路径> --segments keep_segments.json --audio-only
   ```
   - 用 `read_file` **完整复听 `.rough_cut_draft.mp3`**（超过 5 分钟分段听完），结合口播稿（如有）或上下文语义核验：是否还有漏剪的紧邻口误、重复句、卡壳语气词、切口残字、吞字或残留长停顿，并**重点确认全片开头第一个字与结尾最后一个字完整自然、无截断**。
   - 若听出任何问题，一次性修正 `keep_segments.json` 并重新导出草稿复听确认；确认完全干净后再进入正式视频渲染。
4. **渲染高清精剪成片并交付试看**：
   ```bash
   python scripts/rough_cut.py --input <原始视频路径> --segments keep_segments.json
   ```
   - 自动完成波形谷底吸附、非对称呼吸留白防吞字、20ms 音频淡入淡出防爆音、CFR 音画同步与按需温和提亮；输出为当前工作目录的 **`精剪口播-video.mp4`**（不覆盖原视频；后续用户提出修改时自动递增 `-1.mp4`、`-2.mp4`……绝不覆盖历史版本）。
   - 渲染完成后清理临时草稿文件（`.raw_transcript.srt`、`.raw_words.json`、`.rough_cut_draft.mp3`），快速核验成片音画时长同步、画面方向正常，再交付用户试看确认：
     - 简明告知时长精简情况与主要剔除的错重/卡壳片段；
     - 若用户提出修改意见则按反馈微调并另存新版本，用户回复“确认”即进入第 2 步。

---

## 第 2 步：提取与校对字幕

> 回复开头加粗：**`【第 2/4 步：提取与校对字幕】`**

基于**用户确认定稿的精剪视频**运行最高精度转写：

```bash
python scripts/extract_srt.py --input <定稿精剪视频> --output 口播字幕文件.srt --words-json 口播字幕词级.json
```

- 默认使用 Whisper **`medium`** 词级对齐断句（单行 ≤ 16 字，不截断英文词/数字，行尾默认去标点，可选 `--trailing-punct keep-expressive` 保留问号/感叹号），同时保存 `口播字幕词级.json` 供第 3 步关键词精确卡点使用。
- **AI 字幕质检必做**：通读 `口播字幕文件.srt`，统一繁体→简体、纠正英文与技术专有名词（如 `FFmpeg`、`Whisper`、`GitHub`）及同音错别字，写回文件。
- **表格汇报纠错并暂停确认（硬卡点）**：用标准 Markdown 表格列出所有修改（时间段格式 `MM:SS - MM:SS`，严禁用无序列表刷屏）：
  ```markdown
  | 时间段 | 原识别 | 已纠正 | 修改说明 |
  | :--- | :--- | :--- | :--- |
  | 00:00 - 00:03 | 我发现用Gemini模型 | 我发现用 **Gemini** 模型 | 英文规范空格 |
  ```
- **合并顺带确认（少打扰用户）**：
  - 若用户开局未指定画幅，顺带提示：“默认按横屏（16:9）制作，如需竖屏（9:16）或其他画幅请顺便告知。”
  - 若用户未指定动效库，但当前目录扫到**随机命名的疑似动效库文件夹或压缩包**，在此处**加粗询问是否参考**（扫到标准 `motion-preset*` 则加粗告知自动参考；未扫到则不提）。
- 待用户确认后进入第 3 步。

---

## 第 3 步：15 秒样片选风格（含分镜规划与视觉规范）

> 回复开头加粗：**`【第 3/4 步：15 秒样片选风格】`**

> **详细工程实现、Remotion 模板、实时 SFX 合成、卡点 BGM 作曲与安全区参数，执行本步前必读**：
> - [references/visual-rules-and-remotion.md](./references/visual-rules-and-remotion.md)
> - [references/storyboard-schema.md](./references/storyboard-schema.md)
> - [references/sfx-guide.md](./references/sfx-guide.md)
> - [references/bgm-guide.md](./references/bgm-guide.md)

### 1. 素材盘点、参考复刻与原创策略
1. **严格分类盘点**：区分 ① 可用画面素材、② 动效库 / `motion-preset*`（只读保护，压缩包静默解压至 `.preset-unpack/` 读取）、③ 参考视频（**严禁将参考视频原画面剪入成片**）。
   - 标准 `motion-preset*` 目录自动参考并加粗提示；随机命名疑似动效库须经用户确认才用；未扫到则不提。
2. **`motion-preset` 1:1 复刻 SOP**：① `read_file` 看 `preview-frames/` 基准帧 → ② 只读拷贝 `components/` 至 `.remotion-work/src/preset/` 并在风格 1（`参考复刻`）直接 `import` 喂入新数据 → ③ 挂载打包字体/音频至 `public/` → ④ 预览页传 `--motion-preset <目录>`，渲染后用 `analyze_ref_video.py compare` 做 A/B 基准核验。
3. **参考视频四步逆向拆解（若用户提供）**：按“指定维度为主、其余为辅”原则：① `analyze_ref_video.py keyframes` 与 `strip` 抽切镜图集与 12fps 动作条 → ② 定量提取运动轨迹、时长与错峰 → ③ 提取排版、精确 HEX 与 `Cubic-Bezier`/`spring` 写入 `storyboard.json` 及 `参考视频风格分析.md` → ④ Remotion 参数化复刻渲染风格 1 后用 `analyze_ref_video.py compare` 做左右 A/B 对照精修 1～2 轮。
4. **有参考极致复刻 · 无参考零污染从零原创**：
   - 无参考时，禁止套用任何固定风格库、历史模板或固定布局公式！先吃透 `口播字幕文件.srt` 与全部真实素材，从零原创 **3 套空间骨架两两互斥的视觉方案**（各自独立顶层组件，**严禁共享同一布局骨架靠换底色/圆角敷衍**）+ **3 款差异化候选字幕**（写入 `preview_subtitles.json`），并提炼本片专属 `highlightKeywords`。
   - 拍板后的第 4 步全片渲染（尤其是 15 秒之后中后段）必须保持同套风格的构图语法与质感，严禁前 15 秒精装、后面退化换皮；**用户已认可的设计进入打磨阶段时，严格在原方案基础上增量加细节，严禁推倒重做或擅自换掉风格**。
5. **分镜表先行与音画语义自检**：先列「每句台词 → 对应画面」的 `剪辑分镜表.md` 并生成 `storyboard.json`——**验收标准：遮住台词只看画面栏，能猜出这句在讲什么才算合格**；渲染前必须通过 `python scripts/validate_storyboard.py --storyboard storyboard.json` 返回 `ok: true`。

### 2. 硬性视觉剪辑与画面编排铁律
1. **100% 文案驱动、宁缺毋滥**：无参考时从零原创 3 套互斥风格与字幕，严禁套模板或换皮敷衍；**没有明确可视化内容的句子（如过渡句、观点总结），直接切回人物主画面（大景别/全屏），不硬塞素材或信息图凑数；已放过的素材全片不反复复用**。
2. **动态信息图 + 高审美素材协同**：需要视觉化表达时，真实素材精致窗口化呈现，无素材段落按语义搭配 Remotion 动态信息图或色调统一的无水印空镜（存 `assets/stock/`）；严禁“纯色背景孤零零一行大字”或无关土味图库照。
3. **真实官方图标**：提及软件/工具/平台必须使用真实官方图标（优先本机提取或官方源），严禁手绘占位。
4. **录屏连续清晰优先**：一个完整操作用一段连续录屏讲完，严禁 1～2 秒碎切；切入即推近放大核心区，确保手机端看得清点击位置，**绝不为了避让人物小窗而缩小录屏**（冲突时优先隐藏或移位小窗）。
5. **隐私硬脱敏与静止遮罩**：画面中严禁出现网址、价格、真实所在地及个人敏感信息；录屏/截图中包含此类信息时必须遮挡或替换，且**遮挡框必须绑定在素材同一坐标系内保持完全静止，严禁抖动偏移**。
6. **单路人像平滑过渡（杜绝闪帧与硬切）**：纯口播无出镜则关闭 PiP；有出镜人物时，**全片仅挂载唯一一路人像视频源**，小窗（默认右上角 `220×220px` 正方形，用户指令优先覆盖）通过同一容器的缩放与位移平滑过渡，严禁叠加第二路人像导致闪帧、跳帧、重影或双音轨，也禁止全屏与小窗间频繁来回硬切。
7. **关键词词级卡点与阅读停留**：花字、高亮与音效必须卡在关键词说出口的那一刻（严禁句首抢跑或句尾滞后），**禁止使用整句 SRT 时间，必须读取 `口播字幕词级.json` 定位精确发声毫秒点**；屏幕需要阅读的文字必须停够读完的时间，提示词、代码、步骤清单等长段文字**至少停留 ≥ 3 秒**。
8. **零剧透、零闪态、克制运镜**：背景/版式骨架可先铺底防空屏，但**具体信息要点、数据与结论必须随口播讲到才依次出现（绝不提前剧透）**；所有动画进场前严格保持隐藏初始态（如 `extrapolateLeft: 'clamp'`），严禁首帧先露出完成态；**内容不动，画面就不动**，严禁为了“不呆板”让静态画面无意义来回晃动或呼吸缩放。
9. **按需标注 + 全周期避让 + 同步销毁**：仅在文案明确指向画面局部细节时才标注（标 `"highlightRequired": true`，先运行 `python scripts/locate_frames.py --input <素材> --times <秒数>` 读准 `{x, y, w, h}` 并挂在素材同一缩放容器内）；所有叠加花字与标注框在**进场、停留、退场整个显示周期**内都不得挡住人物面部和正文（严禁只查进场第一帧）；底层画面切换或内容变化时，附属框体必须同步撤出、零叠层残留。

### 3. 生成前 15 秒交互式预览页并暂停等待拍板（硬卡点）
1. **初始化数据驱动工程**：复制 `templates/remotion-starter/` 到 `.remotion-work/`，用 `calculateVideoMetadata` 动态计算画幅/帧率/总帧数，所有 `<Sequence>` 使用 `secToFrameRange`。15 秒预览时传 `hideSubtitle: true`（由 HTML 实时叠加同款 CSS 字幕），动态计算 `--frames=0-<fps*15-1>` 渲染至少 3 套样片（**每版必须带完整原声、可直接播放**；有参考时风格 1 与字幕 1 打标 `参考复刻`，其余 2 套为 `AI 原创`；无参考时 3 套均 `AI 原创`）。
2. **现场作曲定制卡点 BGM + 生成审片页**：结合本片文案与节奏编写 `bgm_score.json`（见 `references/bgm-guide.md`），运行 `python scripts/generate_bgm.py bgm_score.json --out bgm_ai_1.mp3` 合成 1～2 首原创卡点 BGM，连同内置 `assets/bgm/`、参考 BGM（如有，置顶）与「不配 BGM」一起打包进 `风格与字幕预览.html`：
   ```bash
   python scripts/build_preview_html.py \
     --styles-json preview_styles.json \
     --subtitle-styles-json preview_subtitles.json \
     --srt 口播字幕文件.srt \
     --topic "<解说方向>" \
     --aspect <实际画幅> \
     --ai-bgm "<定制卡点曲名>=bgm_ai_1.mp3" \
     --keywords "<本片专属关键词，逗号分隔>" \
     --duration 15 \
     --output 风格与字幕预览.html
   ```
   （参考 `motion-preset` 时追加 `--motion-preset <预设目录>`）
3. **发预览前“3 套线框防换皮 + 逐帧自检”硬卡点**：
   ```bash
   python scripts/check_render_frames.py --compare-videos preview-style-1.mp4,preview-style-2.mp4,preview-style-3.mp4 --storyboard storyboard.json --out-dir .render-check
   python scripts/check_render_frames.py --video preview-style-1.mp4 --storyboard storyboard.json --prefix s1 --out-dir .render-check
   python scripts/check_render_frames.py --video preview-style-2.mp4 --storyboard storyboard.json --prefix s2 --out-dir .render-check
   python scripts/check_render_frames.py --video preview-style-3.mp4 --storyboard storyboard.json --prefix s3 --out-dir .render-check
   ```
   用 `read_file` 亲眼核对 `compare_styles_*_wireframe.jpg` 及细节帧：**任意两套去色线框雷同必须推倒重做结构再重渲**，同时确认画面饱满、细节推近清晰、标注无裁切/遮挡、图标字体正常。过关后在回复中简明汇报自检次数与修复项。
4. **启动本地一键回调服务并暂停等待拍板**：后台运行 `python scripts/serve_preview.py --html 风格与字幕预览.html --out preview_selection.json`，把**真实可点链接**（如 `http://127.0.0.1:18765/`）与离线 HTML 路径发给用户，提示点链接可直接点击「确认方案，开始渲染全片」自动回传，或打开离线页复制方案发回。等待确认后再进入第 4 步。

---

## 第 4 步：正式渲染成片与按需风格包沉淀

> 回复开头加粗：**`【第 4/4 步：正式渲染成片】`**

1. **固化方案并渲染全片**：将用户选定的 `themeId`、`subtitleStyleId`、`bgm` 写入 `storyboard.json`（`hideSubtitle: false`），通过 `validate_storyboard.py` 后渲染完整视频：
   - **中文字体**：显式指定跨平台中文字体栈（`PingFang SC` / `Microsoft YaHei` / `Noto Sans SC` 等），杜绝乱码。
   - **实时动态动作音效（内置 `Shouzhuo-SFX`）**：从动画源码提取精确秒数、时长、方向与缓动曲线生成 `sfx_actions.json`，调用 `python scripts/sfx/render_sfx.py sfx_actions.json --out .remotion-work/public/sfx_mix.wav`（详见 `references/sfx-guide.md`，第 3 步 15 秒样片即生效），顶层挂载 `<Audio src={staticFile('sfx_mix.wav')} volume={0.36} />`（克制在 `0.30`～`0.42` 绝不盖过人声；用户要求不要音效则关闭）。
   - **BGM 人声闪避**：启用 BGM 时按 `bgm_path` 与 `bgm_volume_db`（默认 `-18dB`）用 FFmpeg Sidechain Compress（有人声时压低约 `-24dB`）混音。
   - **通用封装**：输出 **`最终成片-video.mp4`**（已存在自动递增 `-1`、`-2`），强制 **`H.264 (libx264) + AAC + yuv420p`**。
2. **全片抽帧自查闭环（严禁未经检验直接交付）**：
   ```bash
   python scripts/check_render_frames.py --video 最终成片-video.mp4 --storyboard storyboard.json --prefix final --out-dir .render-check
   ```
   用 `read_file` 逐帧核验全片核心分镜与标注帧（构图饱满无 15 秒后退化、标注零裁切零遮挡、字幕不越界不撞车、PiP 不遮挡核心、图标字体正常）。发现问题原地修复重渲并复检，交付时如实汇报自查次数与修复清单。
3. **先交付、再按需询问沉淀 `motion-preset`（严禁未验收先自动沉淀）**：
   - 交付成片后用大白话询问用户：看完如果满意且希望以后一键复刻这套风格，说一声即可帮忙沉淀成独立的 `motion-preset*/` 文件夹。
   - **仅在用户明确同意沉淀后执行**（遇重名自动递增 `motion-preset-1/` 等，绝不覆写原目录；用啥沉啥不写死清单）：
     1. `motion-preset.json`（定量 Design Tokens、排版、缓动曲线/时长与动态 `catalog`）；
     2. `ref-subtitle.json`（兼容 `--motion-preset` 预览直连）；
     3. `preview-frames/`（`check_render_frames.py --max-frames 5` 抽 4～5 张基准帧）；
     4. `components/`（仅提纯拍板的 1 套纯净单风格组件，经 `components/index.ts` 导出，零业务硬编码、零断链相对路径/本机绝对路径）；
     5. `assets/`（打包自定义字体/音效/BGM 实体文件）。
   - **沉淀硬卡点校验**：运行 `python scripts/validate_motion_preset.py --preset-dir <目录> --node-modules .remotion-work/node_modules`，确认返回 `ok: true` 后再告知用户完成。
