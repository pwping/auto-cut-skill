# 剪辑分镜表 Schema（Storyboard 规范）

在进入 Remotion 渲染前，必须在当前工作目录生成：
1. **`剪辑分镜表.md`**：供用户快速肉眼审阅每段画面安排。
2. **`storyboard.json`**：供 Remotion 渲染脚本直接读取的结构化时间轴数据。

---

## `storyboard.json` 示例

```json
{
  "aspectRatio": "16:9",
  "width": 1920,
  "height": 1080,
  "fps": 30,
  "userOverrides": {
    "notes": "记录用户在本次提示词中显式指定的覆盖项，渲染前必须逐项核验生效",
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
    "preset": "editorial-light",
    "background": "#FAF6EE",
    "primary": "#2563EB",
    "accent": "#FACC15",
    "danger": "#EF4444",
    "success": "#22C55E",
    "text": "#111827",
    "subtitleStyle": "黑底白字圆角胶囊，高对比易读",
    "chapterBar": true
  },
  "referenceStyle": {
    "enabled": false,
    "videoPath": "",
    "targetDimensions": ["motion", "transitions", "pacing", "color", "subtitle", "layout", "audio"],
    "avgCutIntervalSec": 3.5,
    "colorPalette": { "background": "#FAF6EE", "primary": "#2563EB", "accent": "#FACC15", "text": "#111827" },
    "subtitleStyle": "黑底白字圆角胶囊，关键词高亮",
    "motionStyle": "轻快 spring 物理弹入 + 丝滑卡片交错入场",
    "highlightBoxStyle": "利落描边高亮框 + 周边柔和弱化",
    "audioSfx": "轻量转场音效 + 克制 BGM"
  },
  "voiceoverVideo": "精剪口播-video.mp4",
  "subtitleSrt": "口播字幕文件.srt",
  "bgm": {
    "enabled": false,
    "path": "",
    "duckingDb": -24
  },
  "sfx": {
    "enabled": true,
    "volumeDb": -18,
    "note": "默认开启关键节点轻音效（文字弹入/图标弹出/转场/高亮切换），用户指定关闭时禁用"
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
        { "atSec": 0.2, "type": "pop", "path": "assets/sfx/pop.wav" }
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
          "style": "hand-drawn-circle",
          "color": "#EF4444",
          "targetLine": 3,
          "box": { "x": 18, "y": 38, "w": 52, "h": 8 },
          "label": "环境自检命令"
        },
        {
          "startSec": 9.3,
          "endSec": 12.5,
          "style": "spotlight-dim",
          "color": "#FACC15",
          "targetLine": 7,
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

> **强校验约束**：
> 1. 同一场景内 `highlights` 数组必须按时间升序排列，且严格满足 `highlights[i].startSec >= highlights[i-1].endSec`（框体互斥，上一个完全消失下一个才出现）。
> 2. `layout` 支持 `infographic-stage` / `vs-compare` / `card-matrix` / `evidence-focus` / `full-speaker` / `split-top`，**严禁整部视频靠凑数网图拼贴，也严禁全片套用单一死板模板**。

---

## `剪辑分镜表.md` 模板

```markdown
# 剪辑分镜表

- **画幅**：横屏 16:9（1920×1080 @ 30fps）
- **人物画中画**：开启（右上角 · 正方形）
- **用户本次自定义覆盖项**：无（若用户指定了竖屏、圆形头像、放左下角等，必须在此显式列出并生效）
- **用户动效库**：无（若提供了动效库，标明路径与主要复用的组件/动效类型）
- **参考视频风格**：无（若有参考视频，注明以哪些指定维度为主、其余动效为辅；仅学风格，绝不挪用原片画面）
- **定稿口播**：`精剪口播-video.mp4`
- **字幕文件**：`口播字幕文件.srt`

| 分镜 | 时间戳 | 口播字幕 | 版式 | 画面素材（来源） | 动效 / 聚焦 / 高亮说明 | 头像 PiP |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | 00:00.0 - 00:05.2 | 今天教你用 FFmpeg 和 Whisper 自动剪口播视频。 | 左 2/3 素材窗 + 右 1/3 文字动效 | `assets/stock/editing-desk.mp4`（Pexels 无版权） | 右侧弹出 FFmpeg + Whisper 官方图标与关键词动效 | 显示（右上正方形） |
| 02 | 00:05.2 - 00:12.8 | 看这里，只需要运行这一行检测命令就能检查环境。 | 居中悬浮画框 | `录屏-终端演示.mp4`（本地） | 一上来推近至 (35%, 42%)；6.0-9.2s 高亮第 3 行，9.3-12.5s 切换高亮第 7 行 | 显示（右上正方形） |
```
