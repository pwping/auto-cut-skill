# Auto Cut Video Skill（自动口播视频剪辑 Skill）

[![GitHub Repo](https://img.shields.io/badge/GitHub-pwping%2Fauto--cut--skill-181717?logo=github)](https://github.com/pwping/auto-cut-skill)
[![Engine](https://img.shields.io/badge/Engine-FFmpeg%20%2B%20Whisper%20%2B%20Remotion-blue)](#核心工作流)
[![Aspect Ratio](https://img.shields.io/badge/Output-16%3A9%20%7C%209%3A16%20%7C%20Custom-green)](#核心特性)

一套面向 AI Coding Agent（**Antigravity / Claude Code / Codex**）的全流程口播视频自动剪辑 Skill。

只需把原始口播视频与本地素材放进同一个文件夹，即可自动化完成：**环境检测 → 去停顿/卡壳/错句/重复精剪（版本化多轮确认） → Whisper 精准简体中文字幕提取与校对 → 分镜匹配、卡点音效与数据驱动 Remotion 动效成片**。

---

## 核心特性

- **一步到位的透明环境自检**：自动检测本地 `FFmpeg`、`faster-whisper`（内置 Silero VAD + 最高精度 `large-v3` 模型）与 `Node.js`。缺失时一次性说明免费离线与体积，征得同意后一步到位装好最优组合，绝不先装次级方案后期再反复换装把环境搞乱。
- **最高精度口播精剪与逐字波形双校验（绝不吞字、绝不过度优化刺耳）**：默认采用 `faster-whisper` + `large-v3`（开启 Silero VAD、`beam_size=5`、`temperature=0.0`、`condition_on_previous_text=False`）导出逐字时间戳并结合 FFmpeg 静音波形边界精准落刀，彻底揪出长静音、口癖（嗯/啊/那个）、句中卡壳与说错重录；内置**非对称留白（句首 50ms 避吸气 / 句尾 120ms 留尾音）**与 **20ms 切口防爆音**；支持 **VFR 转 CFR 防手机录屏音画漂移**与长视频分批拼接防内存溢出；**声音够大则不放大**，仅偏小时纯线性温和提亮，仅存在明显环境底噪时按实测底噪自适应温和清噪。
- **版本化确认循环，绝不覆盖旧版**：首次输出 `精剪口播-video.mp4`；根据修改反馈重剪时自动递增输出 `精剪口播-video-1.mp4`、`精剪口播-video-2.mp4`……方便随时对比回退。
- **词级时间戳对齐的精准简体中文 SRT 字幕**：基于定稿精剪视频提取 `口播字幕文件.srt`，直接用 Whisper `word_timestamps` 做精准断句，绝不拦腰截断英文词，自动完成繁简统一、英文/专有名词纠错与行尾标点清理。
- **零污染从零原创 + 前 15 秒交互审片选型（3 套风格 × 3 款字幕）**：拒绝任何预设风格词与固定模板污染——无参考时 100% 由大模型依据当前文案内容与素材从零原创 **3 套空间骨架与视觉风格截然不同的方案 × 3 款原创字幕样式**（并通过 1×3 去色线框对比严防换皮）；有参考视频或动效库时自动呈现 **「1 套`参考复刻` + 2 套`AI 原创`」×「1 款`参考复刻`字幕 + 2 款原创字幕」**，切风格自动从头播放，点确认后本地回调直传 AI 开工。
- **内置数据驱动 Remotion 基础模板 + 自动抽帧质检**：内置 `templates/remotion-starter/`（`calculateMetadata` 动态读画幅/帧率/时长、响应式字幕与 `PiPConfig`、防裁切标注、无漂移帧换算）与 `scripts/check_render_frames.py` 一键抽帧自检，确保预览与最终成片所见即所得。
- **参考视频定量逆向复刻 + A/B 对照精修**：提供参考视频时，通过 `scripts/analyze_ref_video.py` 自动生成带精确时间戳的切镜图集与 `12fps` 动效分解条，定量逆向提取元素运动轨迹、进场时长、字体排版、精确 HEX 配色与 `Cubic-Bezier`/`spring` 缓动曲线，并在 Remotion 复刻后生成左右 A/B 对比图逐项精修，定版后直接沉淀为永久 `motion-preset*/` 资产包。
- **成片满意后按需一键沉淀 `motion-preset` 风格包（零风格写死 · 自动识别复刻）**：成片交付后先由用户验收，待用户满意并确认需要沉淀时，再导出独立目录 **`motion-preset/`**（遇重名自动递增 `motion-preset-1/`、`-2/`，严禁覆盖用户原有动效库），用啥沉啥并动态登记在 `catalog` 中，包含纯净单风格可编译组件、`ref-subtitle.json`、`preview-frames/` 视觉基准快照与实体音频/字体资产，经 `scripts/validate_motion_preset.py` 强校验通过。下次剪辑时，若当前目录扫到 `motion-preset*` 将自动参考并**加粗提示**；若扫到其他随机命名的动效库文件夹或压缩包，则主动**加粗询问**是否参考。
- **动态匹配画幅与帧率**：默认输出 `1920×1080` 横屏、**优先匹配原片帧率**（兼容 25/30/60fps）；支持提示词切换竖屏 `9:16`、`1:1`、`3:4`、`4:3` 等任意画幅，竖屏自动避开平台底部 20% 与右侧 15% 遮挡安全区。
- **四级裁决优先级，个性化指令 100% 生效**：
  > **用户本次提示词显式指令** > **参考视频中用户指定的维度（为主）** > **用户提供的动效库（优先复用）** > **Skill 默认规范与 Agent 自主设计（为辅）**
- **内置 3 首默认 BGM + AI 现场作曲定制卡点音乐 + 审片页实时混音**：全面兼容 `.mp3 / .wav / .m4a / .aac / .flac / .ogg`，默认加载 Skill 内置 `assets/bgm/` 3 首纯音乐，同时内置零依赖 `scripts/generate_bgm.py` 卡点音乐多轨合成引擎——大模型根据当前文案内容、类别、口播口吻与风格现场作曲合成 **1～2 首贴合本片的原创卡点 BGM**，与默认曲库及「不配 BGM」同屏试听混音，确认后自动人声闪避混入成片（`-24dB`）。
- **内置实时动态动作音效引擎（看动画实时合成，拒绝死板贴音）**：内置融合 MIT 开源 `Shouzhuo-SFX` 零依赖 Python 合成引擎（`Whoosh` / `Click` / `Type` / `Select`），直接读取本片动画时间轴、方向与 `cubic-bezier` / `spring` 缓动曲线，现场合成波峰精准对齐、带立体声像扫过的立体声 SFX 轨（`-12dB`～`-16dB` 清晰不盖人声）。
- **全端兼容封装**：最终成片统一导出 `H.264 (libx264) + AAC + yuv420p`，确保微信、手机相册、剪映及各大视频平台 100% 正常播放。

---

## 核心工作流（4 步透明导航）

```mermaid
flowchart LR
    S1["第 1 步：口播精剪<br/>精剪口播-video.mp4"] --> C1{"用户试看确认"}
    C1 -- "需微调（递增 -1/-2）" --> S1
    C1 -- "定稿确认" --> S2["第 2 步：提取与校对字幕<br/>口播字幕文件.srt + 自动纠错"]
    S2 --> C2{"用户确认字幕"}
    C2 -- "需修改" --> S2
    C2 -- "确认无误" --> S3["第 3 步：15 秒样片选风格<br/>风格与字幕预览.html（3 风格 × 3 字幕 × 卡点 BGM）"]
    S3 --> C3{"用户拍板方案<br/>（页面一键确认）"}
    C3 -- "调整" --> S3
    C3 -- "拍板确认" --> S4["第 4 步：正式渲染成片<br/>+ 全片自动抽帧验收"]
    S4 --> OUT["最终成片-video.mp4<br/>（满意后按需沉淀 motion-preset*/）"]
```

---

## 八条硬性视觉剪辑铁律（现代信息图审美标准）

1. **视觉风格、动效与字幕 100% 由当前文案与素材驱动（零污染、零预设、零固定模板）**：绝不限制、不列举也不暗示任何固定风格、布局公式、标注样式或字幕模板！无参考时，完全由大模型依据本次文案与素材从零原创 **3 套空间骨架迥异的视觉风格 + 3 款原创字幕样式**，在第 3 步前 15 秒 HTML 预览页中由用户自由选定。
2. **动态信息图与高审美空镜 / B-roll 协同发力**：用户提供的真实素材（图片、视频/录屏、文档）封装为契合当前风格的精致窗口重点展示；缺失素材的段落按文案内容与情绪灵活搭配 Remotion 原生动态信息图与**强贴合文案语义 + 统一视频风格色调**的高审美无版权空镜/B-roll，严禁凑数贴无关的土味图库照。
3. **真实官方图标**：提到具体软件/工具/平台时，跨平台（Win/macOS/Linux）优先从本地安装目录提取官方图标，本地未安装则从官网/官方图标库获取。
4. **录屏与证据图一上来即推近聚焦**：录屏或关键证据截图切入瞬间平滑推近（Zoom-in）聚焦操作/重点区域。
5. **结合文案克制按需动态标注 + 互斥防重叠**：仅在文案确需指向局部重点时，用 `locate_frames.py` 定位坐标并由大模型结合文案与视频风格用 Remotion 自由生成动态标注（零预设、3 套预览风格各自独立），严格遵守**上一个完全消失，下一个才出现**。
6. **人物画中画（PiP）**：纯口播不放头像；有出镜人物时默认**右上角 `220×220px` 正方形画中画**（可配精致边框与 `LIVE` 徽标），完全服从用户提示词的自定义覆盖。
7. **多版式自由变化与按需配解说**：随口播语义疏密有致地切换空间构图与视觉叙事，拒绝全片死板套模板、拒绝画蛇添足堆砌重复文字，且 15 秒之后绝不退化成换皮模板。
8. **舞台先铺底，焦点随口走 + 精确时间戳对齐**：开场 0.5 秒主体构图先行就位，绝不半屏空等；所有焦点切换、图表增长、清单解锁与卡点音效精确锚定 `口播字幕文件.srt`。

> 若用户提供了**参考视频**，仅提取其指定维度或 6 大风格维度（动效转场、剪辑节奏、配色质感、字体字幕、构图布局、音频 SFX），**严禁将参考视频原画面直接剪入成片**。

---

## 安装与同步更新

### 方式一：安装到全局 Skill 目录（推荐，所有项目通用）

**macOS / Linux：**
```bash
git clone https://github.com/pwping/auto-cut-skill.git ~/.agents/skills/auto-cut-skill
```

**Windows (PowerShell)：**
```powershell
git clone https://github.com/pwping/auto-cut-skill.git "$HOME\.agents\skills\auto-cut-skill"
```

### 方式二：安装到单个项目

```bash
git clone https://github.com/pwping/auto-cut-skill.git .agents/skills/auto-cut-skill
```

### 日常同步更新

后续仓库有新规则或脚本优化时，进入安装目录拉取最新代码即可：

```bash
# macOS / Linux
cd ~/.agents/skills/auto-cut-skill && git pull

# Windows (PowerShell)
Set-Location "$HOME\.agents\skills\auto-cut-skill"; git pull
```

---

## 使用示例

把你的原始口播视频与本地素材（图片、录屏、Logo、BGM、可选参考视频或动效库）放在同一个工作目录下，直接向 Agent 发出指令：

- **1. 默认横屏全流程（自动配卡点音效 + 右上角正方形头像）**
  > 用 `auto-cut` skill 帮我自动剪辑当前目录下的 `原始口播.mp4`。

- **2. 指定竖屏 + 自定义人物头像位置与形状**
  > 帮我把 `口播.mp4` 剪成竖屏 9:16 视频，人物头像改成圆形放到左上角，配合当前文件夹里的录屏和图片素材出片。

- **3. 纯口播（无出镜人物 / 关闭音效）**
  > 这段 `配音.mp4` 是纯口播，不需要人物头像，也不要动效音效，帮我精剪、提字幕并配动态信息图与文字动效。

- **4. 带参考视频（指定维度为主，其余为辅）**
  > 帮我剪辑 `原始口播.mp4`，字幕样式和转场以文件夹里的 `对标参考.mp4` 为主，其余按默认动效来。

- **5. 带本地动效库优先复用**
  > 帮我剪辑 `原始口播.mp4`，动效和转场优先使用 `./my-motion-lib` 里的动效库组件。

---

## 目录结构

```text
auto-cut-skill/
├── SKILL.md                               # 核心 Skill 指令、四阶段工作流与八条铁律
├── README.md                              # 仓库使用文档与安装指南
├── .gitignore                             # 忽略临时视频与渲染缓存（保留 assets/bgm/）
├── assets/
│   └── bgm/                               # 内置默认离线纯音乐曲库
├── references/
│   ├── visual-rules-and-remotion.md       # 画幅安全区、动效库/参考视频规范、Remotion 组件与 SFX/BGM 混音指南
│   ├── storyboard-schema.md               # storyboard.json、剪辑分镜表.md 与 motion-preset.json 标准模板
│   ├── sfx-guide.md                       # 实时动态动作音效合成指南（频段分层、波峰对齐与缓动曲线映射）
│   └── bgm-guide.md                       # 短视频卡点音乐自主作曲与多轨合成指南
├── templates/
│   └── remotion-starter/                  # 数据驱动 Remotion 可复用基础模板（动态画幅/帧率、响应式字幕/PiP/标注）
└── scripts/
    ├── check_env.py                       # 前置检查：检测 FFmpeg / Whisper / CUDA / Node.js 环境
    ├── rough_cut.py                       # 第 1 步：非对称留白、防爆音、VFR 转 CFR、自适应温和降噪与版本递增精剪脚本
    ├── extract_srt.py                     # 第 2 步：Whisper 词级时间戳对齐简体中文精准字幕提取脚本
    ├── locate_frames.py                   # 第 3 步：抽取带 0-100% 坐标标尺网格的录屏/截图定位图
    ├── analyze_ref_video.py               # 第 3 步：参考视频带时间戳关键帧图集、12fps 动效条与左右 A/B 复刻对比图
    ├── validate_storyboard.py             # 第 3/4 步：渲染前硬卡点强校验（画幅/覆盖项落位/防漏标/防重叠/素材存在性）
    ├── build_preview_html.py              # 第 3 步：生成「3 风格 × 3 字幕 × 卡点 BGM」交互式审片选型页（支持 --ai-bgm 与 --motion-preset）
    ├── generate_bgm.py                    # 第 3 步：零依赖短视频卡点 BGM 多轨合成引擎（按文案自由作曲生成无缝循环音乐）
    ├── serve_preview.py                   # 第 3 步：本地多线程审片回调服务（点击确认即回传 AI）
    ├── check_render_frames.py             # 第 3/4 步：按 storyboard.json 自动批量抽帧质检 & 导出预设视觉基准帧
    ├── validate_motion_preset.py          # 第 4 步：沉淀包硬卡点验收（动态 catalog/防断链/实体资产/独立 TS 编译）
    └── sfx/                               # 内置实时动态动作音效合成引擎（源自 Shouzhuo-SFX-skill, MIT）
        ├── render_sfx.py                  # 读取动作时间轴与缓动曲线，实时合成立体声 SFX WAV 与 cue 表
        └── synth/                         # Click / Type / Select / Whoosh 四个零依赖物理合成器
```

---

## 本地运行依赖说明

本 Skill 依赖的工具均为**开源免费、完全本地运行**，首次执行时会自动通过 `scripts/check_env.py` 检测，缺失时再引导你确认安装：

| 工具 | 用途 | 约占体积 | 说明 |
| :--- | :--- | :--- | :--- |
| **FFmpeg / FFprobe** | 口播精剪、音频降噪/响度统一、抽帧、封装 | ~100 MB | 开源免费，本地运行 |
| **Whisper**（`faster-whisper` / `openai-whisper`） | 中文语音识别与词级精准时间戳提取 | ~1.5–3 GB（模型） | 推荐 `large-v3-turbo` 或 `medium`，离线保护隐私 |
| **Node.js + Remotion** | 第 3/4 步信息图动效、录屏推近、高亮框与画中画渲染 | ~30 MB + 依赖 | 开源免费，高质量视频渲染引擎 |

---

## 开源致谢（Acknowledgments）

- 实时动态动作音效合成引擎（`scripts/sfx/`）融合自开源项目 [Shouzhuo-SFX-skill](https://github.com/Shouzhuo03/Shouzhuo-SFX-skill)（MIT License），完整许可证保留于 `scripts/sfx/LICENSE-shouzhuo-sfx.txt`。
