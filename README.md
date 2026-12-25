# Auto Cut Video Skill（自动口播视频剪辑 Skill）

[![GitHub Repo](https://img.shields.io/badge/GitHub-pwping%2Fauto--cut--skill-181717?logo=github)](https://github.com/pwping/auto-cut-skill)
[![Engine](https://img.shields.io/badge/Engine-FFmpeg%20%2B%20Whisper%20%2B%20Remotion-blue)](#核心工作流)
[![Aspect Ratio](https://img.shields.io/badge/Output-16%3A9%20%7C%209%3A16-green)](#核心特性)

一套面向 AI Coding Agent（**Antigravity / Claude Code / Codex**）的全流程口播视频自动剪辑 Skill。

只需把原始口播视频与本地素材放进同一个文件夹，即可自动化完成：**环境检测 → 去停顿/卡壳/错句/重复精剪（版本化多轮确认） → Whisper 精准简体中文字幕提取与校对 → 分镜匹配、轻音效与 Remotion 动效成片**。

---

## 核心特性

- **透明零焦虑的环境自检**：自动检测本地 `FFmpeg`、`Whisper` 与 `Node.js`。已安装直接开工；缺失时清晰告知工具开源免费、本地离线不上传隐私视频及模型体积，**征得用户明确同意后再安装**。
- **有“呼吸感”的口播精剪**：自动切除长静音、口癖（嗯/啊/那个）、卡壳、说错重录与重复废句；内置 **120ms 呼吸感留白**、**20ms 切口防爆音淡入淡出**、**低切降噪与 `-14 LUFS` 响度统一**。
- **版本化确认循环，绝不覆盖旧版**：首次输出 `精剪口播-video.mp4`；根据修改反馈重剪时自动递增输出 `精剪口播-video-1.mp4`、`精剪口播-video-2.mp4`……方便随时对比回退。
- **精准简体中文 SRT 字幕**：基于定稿精剪视频提取 `口播字幕文件.srt`，自动完成繁简统一、英文/技术专有名词纠错与单行 ≤16 字智能断句。
- **默认横屏 16:9，支持竖屏 9:16**：默认输出 `1920×1080` 横屏；支持提示词切换 `1080×1920` 竖屏，并自动避开平台底部 20% 与右侧 15% 遮挡安全区。
- **四级裁决优先级，个性化指令 100% 生效**：
  > **用户本次提示词显式指令** > **参考视频中用户指定的维度（为主）** > **用户提供的动效库（优先复用）** > **Skill 默认规范与 Agent 自主设计（为辅）**
- **默认克制轻音效（SFX）+ BGM 人声闪避**：未提供参考视频与动效库时，自动为文字弹入、官方图标弹出、高亮框切换与转场搭配 `-16dB`～`-22dB` 无版权轻音效；支持 BGM 自动人声闪避（`-24dB`）。
- **全端兼容封装**：最终成片统一导出 `H.264 (libx264) + AAC + yuv420p`，确保微信、手机相册、剪映及各大视频平台 100% 正常播放。

---

## 核心工作流

```mermaid
flowchart LR
    S0["阶段 0：环境自检<br/>FFmpeg / Whisper / Node"] --> S1["阶段 1：口播精剪<br/>精剪口播-video.mp4"]
    S1 --> C1{"用户试看确认"}
    C1 -- "需微调（递增 -1/-2）" --> S1
    C1 -- "定稿确认" --> S2["阶段 2：Whisper 字幕<br/>口播字幕文件.srt + AI 校对"]
    S2 --> S3["阶段 3：分镜与渲染<br/>剪辑分镜表.md + Remotion 动效"]
    S3 --> OUT["最终成片-video.mp4<br/>H.264 + AAC + yuv420p"]
```

---

## 七条硬性视觉剪辑铁律

1. **真实官方图标**：提到具体软件/工具/平台时，优先从本地安装目录提取官方图标，本地未安装则从官网/官方图标库获取，严禁自绘占位图标。
2. **拒绝“纯一行大字”空画面**：严禁纯色背景干放一行大字，所有画面必须以“素材图/视频/录屏 + 文字动效”结合呈现；本地缺素材时自动检索无版权争议素材（Pexels / Pixabay / Unsplash / Wikimedia Commons）。
3. **录屏一上来即推近操作处**：录屏切入画面瞬间平滑推近（Zoom-in）聚焦到实际操作区域，避免全屏字小看不清。
4. **单点高亮**：展示代码、列表、文档或步骤时，口播强调哪一行就**只标记高亮那一行**，其余弱化。
5. **框体互斥（防叠罗汉）**：高亮框、标注框、卡片必须**上一个完全消失，下一个才出现**，绝不叠层残留。
6. **人物画中画（PiP）**：纯口播不放头像；有出镜人物时默认裁切为**正方形置于右上角**，且完全服从用户在提示词中对开关、位置、形状与尺寸的自定义覆盖。
7. **时间戳严格对齐**：所有画面切换、图标弹出、高亮显隐与轻音效触发严格锚定 `口播字幕文件.srt` 时间戳。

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

- **1. 默认横屏全流程（自动配轻音效 + 右上角正方形头像）**
  > 用 `auto-cut` skill 帮我自动剪辑当前目录下的 `原始口播.mp4`。

- **2. 指定竖屏 + 自定义人物头像位置与形状**
  > 帮我把 `口播.mp4` 剪成竖屏 9:16 视频，人物头像改成圆形放到左上角，配合当前文件夹里的录屏和图片素材出片。

- **3. 纯口播（无出镜人物 / 关闭音效）**
  > 这段 `配音.mp4` 是纯口播，不需要人物头像，也不要动效音效，帮我精剪、提字幕并全网配无版权素材与文字动效。

- **4. 带参考视频（指定维度为主，其余为辅）**
  > 帮我剪辑 `原始口播.mp4`，字幕样式和转场以文件夹里的 `对标参考.mp4` 为主，其余按默认动效来。

- **5. 带本地动效库优先复用**
  > 帮我剪辑 `原始口播.mp4`，动效和转场优先使用 `./my-motion-lib` 里的动效库组件。

---

## 目录结构

```text
auto-cut-skill/
├── SKILL.md                               # 核心 Skill 指令、四阶段工作流与七条铁律
├── README.md                              # 仓库使用文档与安装指南
├── .gitignore                             # 忽略视频产物、渲染缓存与临时抽帧
├── references/
│   ├── visual-rules-and-remotion.md       # 画幅安全区、动效库/参考视频规范、Remotion 组件与 SFX/BGM 混音指南
│   └── storyboard-schema.md               # storyboard.json 与 剪辑分镜表.md 标准模板
└── scripts/
    ├── check_env.py                       # 阶段 0：检测 FFmpeg / Whisper / CUDA / Node.js 环境
    ├── rough_cut.py                       # 阶段 1：带呼吸感留白、防爆音、-14 LUFS 与版本递增的口播精剪脚本
    └── extract_srt.py                     # 阶段 2：Whisper 简体中文精准字幕提取与智能断句脚本
```

---

## 本地运行依赖说明

本 Skill 依赖的工具均为**开源免费、完全本地运行**，首次执行时会自动通过 `scripts/check_env.py` 检测，缺失时再引导你确认安装：

| 工具 | 用途 | 约占体积 | 说明 |
| :--- | :--- | :--- | :--- |
| **FFmpeg / FFprobe** | 口播精剪、音频降噪/响度统一、封装 | ~100 MB | 开源免费，本地运行 |
| **Whisper**（`faster-whisper` / `openai-whisper`） | 中文语音识别与精准时间戳提取 | ~1.5–3 GB（模型） | 推荐 `large-v3-turbo` 或 `medium`，离线保护隐私 |
| **Node.js + Remotion** | 阶段 3 文字动效、录屏推近、高亮框与画中画渲染 | ~30 MB + 依赖 | 开源免费，高质量视频渲染引擎 |
