# 剪辑分镜表 Schema（Storyboard 规范）

在进入 Remotion 渲染前，必须在当前工作目录生成：
1. **`剪辑分镜表.md`**：供用户快速肉眼审阅每段画面安排。
2. **`storyboard.json`**：供 Remotion 渲染工程（`templates/remotion-starter/`）与校验/抽帧脚本直接读取的结构化时间轴数据。

---

## `storyboard.json` 示例

```json
{
  "aspectRatio": "16:9",
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "durationSec": 12.8,
  "highlightKeywords": ["FFmpeg", "Whisper", "环境自检"],
  "userOverrides": {
    "notes": "记录用户在本次提示词中显式指定的覆盖项，必须同步落位到顶层 aspectRatio / width / height / fps / pip 字段（validate_storyboard.py 自动核验）",
    "aspectRatio": null,
    "pipPosition": null,
    "pipShape": null,
    "pipEnabled": null,
    "extraRules": []
  },
  "motionLibrary": {
    "enabled": false,
    "path": "",
    "types": ["remotion-components", "lottie", "alpha-video", "sfx"],
    "priorityNote": "未与用户指令或参考视频指定维度冲突时，优先复用本动效库"
  },
  "theme": {
    "topicDirection": "根据字幕文案自动推测的解说方向（如科技教程/财经复盘/历史人文等）",
    "selectedThemeId": "style-1",
    "selectedSubtitleStyleId": "sub-1",
    "candidateThemes": [
      { "id": "style-1", "name": "风格A名称", "badge": "AI 原创", "desc": "推荐理由", "video": "preview-style-1.mp4", "colors": ["#FAF6EE", "#2563EB", "#FACC15"] },
      { "id": "style-2", "name": "风格B名称", "badge": "AI 原创", "desc": "推荐理由", "video": "preview-style-2.mp4", "colors": ["#F4F6FA", "#FFFFFF", "#10B981"] },
      { "id": "style-3", "name": "风格C名称", "badge": "AI 原创", "desc": "推荐理由", "video": "preview-style-3.mp4", "colors": ["#F2FBF7", "#0F766E", "#F97316"] }
    ],
    "chapterBar": true
  },
  "referenceStyle": {
    "enabled": false,
    "videoPath": "",
    "targetDimensions": ["motion", "transitions", "pacing", "color", "subtitle", "layout", "audio"],
    "avgCutIntervalSec": 3.5,
    "colorPalette": { "background": "#FAF6EE", "surface": "#FFFFFF", "primary": "#2563EB", "accent": "#FACC15", "text": "#111827" },
    "typographySpec": { "fontFamily": "无衬线粗黑体", "heroPx": 64, "bodyPx": 24, "lineHeight": 1.2, "letterSpacing": "-0.02em", "fontWeightBold": 900 },
    "motionCurves": {
      "enterBezier": [0.22, 1, 0.36, 1],
      "exitBezier": [0.4, 0, 1, 1],
      "springConfig": { "damping": 16, "stiffness": 170, "mass": 1 },
      "titleEnterMs": 320,
      "cardEnterMs": 380,
      "staggerMs": 120
    },
    "elementTracks": [
      { "element": "主标题", "trajectory": "translateY(28px -> 0) + opacity(0 -> 1)", "enterOffsetMs": 0, "durationMs": 320 },
      { "element": "重点卡片", "trajectory": "scale(0.94 -> 1) + opacity(0 -> 1)", "enterOffsetMs": 120, "durationMs": 380 }
    ],
    "subtitleStyle": "深色胶囊，关键词高亮",
    "highlightBoxStyle": "利落描边高亮框 + 周边柔和弱化",
    "audioSfx": "清晰克制卡点音效 + 人声闪避 BGM",
    "abCompareRounds": 1
  },
  "voiceoverVideo": "精剪口播-video.mp4",
  "subtitleSrt": "口播字幕文件.srt",
  "bgm": {
    "enabled": false,
    "path": "",
    "volumeDb": -18,
    "duckingDb": -24
  },
  "sfx": {
    "enabled": true,
    "engine": "shouzhuo-sfx",
    "actionsFile": "sfx_actions.json",
    "volume": 0.36,
    "volumeDb": -14,
    "note": "默认使用内置零依赖 scripts/sfx/render_sfx.py 按动画时间轴与缓动曲线实时合成波峰对齐立体声 SFX，用户指定关闭时禁用"
  },
  "pip": {
    "hasSpeaker": true,
    "enabled": true,
    "position": "top-right",
    "shape": "square",
    "size": 220
  },
  "scenes": [
    {
      "id": "scene-01",
      "chapter": "01 核心亮点",
      "startSec": 0.0,
      "endSec": 5.2,
      "subtitleText": "今天教你用 FFmpeg 和 Whisper 自动剪口播视频。",
      "visualType": "infographic-matrix",
      "layout": "card-matrix",
      "mediaPath": "",
      "icons": [
        {
          "tool": "FFmpeg",
          "iconPath": "assets/icons/ffmpeg.png",
          "source": "official"
        },
        {
          "tool": "Whisper",
          "iconPath": "assets/icons/openai.png",
          "source": "official"
        }
      ],
      "kineticText": "自动剪辑口播工作流",
      "sfx": [
        { "atSec": 0.2, "type": "uiSwitch" }
      ],
      "transition": "spring-pop",
      "showPip": true
    },
    {
      "id": "scene-02",
      "chapter": "02 实操演示",
      "startSec": 5.2,
      "endSec": 12.8,
      "subtitleText": "看这里，只需要运行这一行检测命令就能检查环境。",
      "visualType": "evidence-window",
      "layout": "evidence-focus",
      "mediaPath": "录屏-终端演示.mp4",
      "highlightRequired": true,
      "zoom": {
        "enabled": true,
        "focusX": 35,
        "focusY": 42,
        "scale": 1.65
      },
      "highlights": [
        {
          "startSec": 6.0,
          "endSec": 9.2,
          "style": "<本片自由原创并全片统一的标注风格标识>",
          "color": "#FACC15",
          "labelPosition": "auto",
          "box": { "x": 18, "y": 38, "w": 52, "h": 8 },
          "label": "环境自检命令"
        },
        {
          "startSec": 9.3,
          "endSec": 12.5,
          "style": "<本片自由原创并全片统一的标注风格标识>",
          "color": "#34D399",
          "labelPosition": "auto",
          "box": { "x": 18, "y": 54, "w": 46, "h": 8 },
          "label": "检测通过输出"
        }
      ],
      "transition": "slide-left",
      "showPip": true
    }
  ]
}
```

> **强校验约束（由 `scripts/validate_storyboard.py` 自动检查）**：
> 1. `width` / `height` / `fps` 必须有效，且 `userOverrides` 中指定的非空覆盖项必须同步落位到顶层字段。
> 2. 同一场景内 `highlights` 数组必须按时间升序排列，落在所属场景时间区间内，且严格满足 `highlights[i].startSec >= highlights[i-1].endSec`（框体互斥，上一个完全消失下一个才出现）；全片只允许使用同一种标注样式。
> 3. 画面标注遵循**结合通篇文案、克制按需**原则：是否标注由模型结合语境自主判断（无需标注时 `highlights` 可为空）；仅当场景明确标明 `"highlightRequired": true` 时，才校验必须提供精准 `highlights`。
> 4. `layout` 支持 `infographic-stage` / `vs-compare` / `card-matrix` / `evidence-focus` / `full-speaker` / `split-top`，**严禁整部视频靠凑数网图拼贴，也严禁多场景全片只用单一全屏版式**。

---

## `剪辑分镜表.md` 模板

```markdown
# 剪辑分镜表

- **画幅与帧率**：横屏 16:9（1920×1080 @ 30fps，帧率匹配原片）
- **人物画中画**：开启（右上角 · 正方形 `220×220px`）
- **最终确认风格与字幕**：视觉风格 `style-1` + 字幕样式 `sub-1` + BGM（经第 3 步 `风格与字幕预览.html` 确认）
- **用户本次自定义覆盖项**：无（若用户指定了竖屏、圆形头像、放左下角等，必须在此显式列出并生效）
- **用户动效库**：无（若提供了动效库，标明路径与主要复用的组件/动效类型）
- **参考视频风格**：无（若有参考视频，注明以哪些指定维度为主、其余动效为辅；仅学风格，绝不挪用原片画面）
- **定稿口播**：`精剪口播-video.mp4`
- **字幕文件**：`口播字幕文件.srt`

| 分镜 | 时间戳 | 口播字幕 | 版式 | 画面素材（来源） | 动效 / 聚焦 / 高亮说明 | 头像 PiP |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | 00:00.0 - 00:05.2 | 今天教你用 FFmpeg 和 Whisper 自动剪口播视频 | `card-matrix` | 官方图标 `ffmpeg.png`、`openai.png` | 双工具卡片铺底并依次聚焦高亮 | 显示（右上正方形） |
| 02 | 00:05.2 - 00:12.8 | 看这里，只需要运行这一行检测命令就能检查环境 | `evidence-focus` | `录屏-终端演示.mp4`（本地） | 一上来推近至 (35%, 42%)；6.0-9.2s 高亮环境自检命令，9.3-12.5s 切换高亮检测输出 | 显示（右上正方形） |
```

---

## `参考视频风格分析.md` 模板（给用户看得明白的 6 维度拆解表）

当用户提供了参考视频时，除写入 `storyboard.json` 外，**必须在当前工作目录生成本文件**，用大白话把识别结果展示给用户：

```markdown
# 参考视频风格分析

- **参考视频**：`对标参考.mp4`（仅学习风格与节奏，绝不挪用原片画面）
- **参考模式**：按用户指定维度为主，其余动效为辅（或：全维度参考）

| 分析维度 | 采用状态 | 从参考视频定量逆向识别到的特征 | 本次将如何复刻落地 |
| :--- | :--- | :--- | :--- |
| **1. 动效、轨迹与缓动曲线** | ✅ 采用为主 | 标题 `translateY(28->0)` 历时 `320ms`，缓动 `cubic-bezier(0.22, 1, 0.36, 1)`；卡片错峰 `120ms` 轻微回弹 `spring(16, 170)` | Remotion 中使用 `Easing.bezier(0.22, 1, 0.36, 1)` 与 `spring` 精确复现并经 A/B 对比帧校准 |
| **2. 剪辑节奏** | ✅ 采用为主 | 平均每 `3.2 秒` 切一次画面，开头 3 秒直接抛核心结论卡片 | 按每 3～4 秒一个视觉变化点拆解分镜，开场直接出结论卡 |
| **3. 配色与质感** | ✅ 采用为主 | 底色 `#FAF6EE` 微点阵 + 卡片 `#FFFFFF` + 主色 `#2563EB` / 强调 `#FACC15` + 利落描边与阴影 | 沿用同款精确 HEX 配色与卡片质感，A/B 对照无明显色差 |
| **4. 字体与字幕排版** | ✅ 采用为主 | 粗体无衬线（标题 `64px/900`，行高 `1.2`）；底部黑底白字圆角胶囊，关键词 `#FACC15` 放大 | 复刻同级字号权重与底部胶囊字幕 CSS，并生成 `ref-subtitle.json` |
| **5. 构图与人物布局** | 🔄 按用户指令覆盖 | 参考片为左下角圆形头像 + 主舞台信息图 | 沿用主舞台信息图布局；头像按你本次指令保持右上角正方形 |
| **6. 音频与轻音效** | ➖ 沿用默认 | 转场配清脆“啵/嗖”轻音效，无重鼓点背景乐 | 在弹卡与转场节点叠加 `-14dB` 克制卡点音效，不抢人声 |
```

---

## `motion-preset/` 完整沉淀包规范（零风格写死 · 满意后按需沉淀 · 自动递增防覆盖）

第 4 步全片渲染并抽帧验收交付后，**先询问用户对成片是否满意以及是否需要沉淀风格包**；仅在用户明确确认需要沉淀后，在当前工作目录生成独立的 **`motion-preset/`** 目录（若已存在则自动递增为 **`motion-preset-1/`**、**`motion-preset-2/`**……**严禁修改或覆盖用户原有动效库**），并通过 `python scripts/validate_motion_preset.py --preset-dir <目录> --node-modules .remotion-work/node_modules` 强校验。

### 标准目录结构（只固定协议，绝不写死具体风格与组件名——本片实际用了啥就沉啥）

```text
motion-preset/
├── motion-preset.json        # 完整 Design Tokens + 动态 catalog 组件清单（仅提纯最终选中的 1 套风格）
├── ref-subtitle.json         # 直连 build_preview_html.py --motion-preset 的标准字幕 CSS 配置
├── preview-frames/           # 由 check_render_frames.py --max-frames 5 自动抽出的 4~5 张成片视觉基准帧
├── assets/
│   ├── fonts/                # 若使用了非系统字体，打包真实 .ttf/.woff2 文件
│   ├── sfx/                  # 若使用了自定义本地音效，打包实体文件（用 @remotion/sfx 则无需空目录）
│   └── bgm/                  # 若本片启用了 BGM，拷贝实际使用的音频文件
└── components/               # 纯净单风格、零业务硬编码、零断链、可独立通过 tsc --noEmit 的参数化组件
    ├── index.ts              # 统一导出所有 catalog 中登记的组件
    └── <按本片实际自由命名的参数化组件>.tsx
```

### 1. `ref-subtitle.json` 示例（直连第 3 步预览页）

```json
{
  "id": "ref-preset-subtitle",
  "name": "参考复刻字幕",
  "desc": "1:1 复刻自 motion-preset 风格包",
  "badge": "参考复刻",
  "keywordHighlight": true,
  "keywordColor": "#FACC15",
  "css": "background: rgba(17, 24, 39, 0.94); color: #ffffff; font-size: clamp(14px, 2.0vw, 24px); padding: 7px 22px; border-radius: 12px; border: 1.5px solid rgba(250, 204, 21, 0.38); box-shadow: 0 6px 22px rgba(0, 0, 0, 0.3);"
}
```

### 2. `motion-preset.json` 示例（核心新增动态 `catalog` 登记表）

```json
{
  "schemaVersion": "2.1",
  "meta": {
    "presetName": "<本片最终选定的风格名称>",
    "derivedFrom": "AI 原创（若基于参考视频或动效库，在此记录来源名）",
    "topicDirection": "<本片题材方向>",
    "aspectRatio": "16:9",
    "width": 1920,
    "height": 1080,
    "fps": 30
  },
  "theme": {
    "id": "selected-theme",
    "background": "#F3F6FC",
    "bgPattern": "<背景材质/底纹/光晕描述>",
    "surface": "#FFFFFF",
    "surfaceMuted": "#E8EEF7",
    "border": "rgba(15,23,42,0.08)",
    "borderWidth": 1.5,
    "radius": 28,
    "shadow": "0 24px 60px rgba(15,23,42,0.10)",
    "primary": "#2563EB",
    "accent": "#10B981",
    "danger": "#E11D48",
    "success": "#059669",
    "text": "#0F172A",
    "textMuted": "#475569",
    "topNavStyle": "<顶部或侧边章节导航样式描述>"
  },
  "typography": {
    "fontFamily": "\"PingFang SC\", \"Hiragino Sans GB\", \"Microsoft YaHei\", \"Noto Sans SC\", sans-serif",
    "bundledFonts": [],
    "heroTitlePx": 56,
    "cardTitlePx": 36,
    "bodyPx": 22,
    "numberImpactPx": 96,
    "lineHeight": 1.25,
    "letterSpacing": "-0.01em",
    "fontWeightRegular": 600,
    "fontWeightBold": 900
  },
  "subtitle": {
    "styleId": "<本片最终选定的字幕风格标识>",
    "name": "<字幕风格名称>",
    "stripTrailingPunctuation": true,
    "keepInlinePunctuation": true,
    "maxCharsPerLine": 16,
    "bottomOffset": "5.5%",
    "portraitBottomOffset": "22%",
    "previewCss": "<完整字幕 CSS，供下次预览页 1:1 复现>",
    "refSubtitleFile": "ref-subtitle.json"
  },
  "highlight": {
    "uniqueStyle": "<本片全片统一的标注风格标识>",
    "description": "<本片原创或复刻的标注形态与动效描述>",
    "adaptiveLabelPlacement": "auto (y < 14% 自动切 bottom)",
    "exclusiveRule": "全片全局统一只用这一种标注样式，且严格互斥（上一个消失下一个才出现）"
  },
  "pip": {
    "enabled": true,
    "position": "top-right",
    "shape": "square",
    "sizePx": 220,
    "showLiveBadge": true,
    "fullSpeakerAtOutro": true
  },
  "motion": {
    "cubicBezier": {
      "enter": [0.22, 1, 0.36, 1],
      "exit": [0.4, 0, 1, 1],
      "emphasis": [0.34, 1.56, 0.64, 1],
      "transition": [0.65, 0, 0.35, 1]
    },
    "springConfig": { "damping": 20, "stiffness": 110, "mass": 1 },
    "elementTimingsMs": {
      "titleEnterMs": 320,
      "cardEnterMs": 380,
      "staggerMs": 120,
      "transitionMs": 280
    },
    "ambientDescription": "<进场后的持续动态呼吸感描述>",
    "transitionDescription": "<镜头切场与推近节奏描述>",
    "staggerFrames": 8,
    "avgSceneIntervalSec": 4.5
  },
  "audio": {
    "voiceover": {
      "strategy": "adaptive-linear-only",
      "targetLufs": -17.0,
      "quietThresholdLufs": -19.0,
      "denoiseMode": "auto",
      "padStartSec": 0.05,
      "padEndSec": 0.12,
      "cutFadeSec": 0.02
    },
    "sfx": {
      "enabled": true,
      "engine": "shouzhuo-sfx",
      "volume": 0.36,
      "volumeDb": -14,
      "profile": {
        "whoosh": { "tone": 48, "weight": 60 },
        "click": { "crisp": 58, "hardness": 52 },
        "select": { "tone": 52, "select_snap": 55 }
      }
    },
    "bgm": {
      "enabled": false,
      "path": "",
      "volumeDb": -18,
      "duckingDb": -24
    }
  },
  "previewFramesDir": "preview-frames/",
  "catalog": [
    { "kind": "tokens", "exportName": "PRESET_TOKENS", "file": "components/tokens.ts", "desc": "本风格唯一色板、字体栈、圆角阴影与物理缓动参数" },
    { "kind": "shell", "exportName": "PresetShell", "file": "components/PresetShell.tsx", "desc": "背景材质、持续动态底纹与参数化章节导航（接收 chapters Props）" },
    { "kind": "subtitle", "exportName": "PresetSubtitleBar", "file": "components/PresetSubtitleBar.tsx", "desc": "参数化字幕组件（接收 subtitles 与 keywords Props）" },
    { "kind": "pip", "exportName": "PresetSpeakerPiP", "file": "components/PresetSpeakerPiP.tsx", "desc": "完整支持 PiPConfig 的人物画中画" },
    { "kind": "highlight", "exportName": "PresetMediaHighlight", "file": "components/PresetMediaHighlight.tsx", "desc": "本片全片唯一画面本体标注组件" },
    { "kind": "media-frame", "exportName": "PresetMediaFrame", "file": "components/PresetMediaFrame.tsx", "desc": "本片实际使用的素材窗口封装载体与推近容器" },
    { "kind": "motion", "exportName": "PresetMotionTitle", "file": "components/PresetMotion.tsx", "desc": "本片实际使用的文字入场/聚焦/转场动效原语" },
    { "kind": "layout", "exportName": "PresetStageLayout", "file": "components/PresetLayouts.tsx", "desc": "本片实际使用的核心信息图版式组件（按实际自由命名，用啥沉啥，不写死固定列表）" }
  ]
}
```
