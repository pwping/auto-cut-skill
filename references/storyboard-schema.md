# 分镜规划与风格包沉淀规范（精简版）

本文件定义可选的分镜参考结构（`storyboard.json`）、预览配置（`preview_styles.json` / `preview_subtitles.json`）以及用户确认满意后的 `motion-preset/` 沉淀格式。**以把视频做活、做顺为最高目标，不要为了填满字段而牺牲动态表现。**

---

## 1. 20 秒预览页输入文件（第 3 步）

### `preview_styles.json`（只做最合适的一套）
```json
[
  {
    "id": "main-style",
    "name": "<本片风格名称>",
    "badge": "AI 精做",
    "desc": "<一句话说明画风与动效亮点>",
    "video": "preview-style-1.mp4",
    "colors": ["#0F172A", "#38BDF8", "#FACC15"]
  }
]
```
> 若有参考视频或 `motion-preset`，将 `badge` 标为 `"参考复刻"`。

### `preview_subtitles.json`（3 款差异化候选字幕）
```json
[
  {
    "id": "sub-1",
    "name": "<字幕款式 1>",
    "badge": "AI 原创",
    "desc": "<简短视觉说明>",
    "keywordHighlight": true,
    "keywordColor": "#FACC15",
    "css": "<完整字幕 CSS，预览页与成片 1:1 一致>"
  }
]
```

---

## 2. `storyboard.json` 轻量推荐结构

可按需精简或扩展字段，重点支持**视频素材动态播放（起止点/变速）**、**点击动效坐标**与**人物头像阶段动线**：

```json
{
  "aspectRatio": "9:16",
  "width": 1080,
  "height": 1920,
  "fps": 30,
  "durationSec": 65.0,
  "voiceoverVideo": "精剪口播-video.mp4",
  "subtitleSrt": "口播字幕文件.srt",
  "highlightKeywords": ["关键术语1", "关键术语2"],
  "pipTimeline": [
    { "startSec": 0.0, "endSec": 5.0, "mode": "large-intro", "x": 50, "y": 24, "size": 420, "shape": "rounded" },
    { "startSec": 5.0, "endSec": 58.0, "mode": "corner", "x": 84, "y": 14, "size": 200, "shape": "circle" },
    { "startSec": 58.0, "endSec": 65.0, "mode": "full-outro" }
  ],
  "bgm": {
    "enabled": true,
    "path": "bgm_ai_1.mp3",
    "volumeDb": -18,
    "duckingDb": -24
  },
  "scenes": [
    {
      "id": "scene-01",
      "startSec": 0.0,
      "endSec": 5.0,
      "visualType": "speaker-hook",
      "kineticText": "开场核心金句"
    },
    {
      "id": "scene-02",
      "startSec": 5.0,
      "endSec": 14.5,
      "visualType": "screen-video",
      "mediaPath": "1.操作录屏.mp4",
      "mediaWidth": 1179,
      "mediaHeight": 2556,
      "videoStartSec": 0.0,
      "videoEndSec": 9.5,
      "playbackRate": 1.0,
      "zoom": { "focusX": 52, "focusY": 68, "scale": 1.35 },
      "clicks": [
        { "atSec": 6.4, "durationSec": 0.9, "mediaSec": 1.4, "x": 52.0, "y": 68.5, "targetText": "操作按钮A", "label": "执行操作A" },
        { "atSec": 10.2, "durationSec": 0.9, "mediaSec": 5.2, "x": 50.0, "y": 82.0, "targetText": "确认按钮B", "label": "确认操作B" }
      ],
      "highlights": [
        { "startSec": 7.6, "endSec": 9.8, "mediaSec": 2.6, "style": "custom-focus", "targetText": "关键字段/数值区", "label": "重点关注内容", "box": { "x": 20.0, "y": 38.0, "w": 60.0, "h": 10.0 } }
      ]
    }
  ]
}
```

---

## 3. `motion-preset/` 按需沉淀规范（第 4 步满意后再执行）

仅在用户看完完整成片、明确表示要沉淀风格包时生成独立目录 `motion-preset/`（重名递增 `motion-preset-1/`，绝不覆盖旧包）：

```text
motion-preset/
├── motion-preset.json   # 配色、字体、动效曲线与 catalog 组件清单
├── ref-subtitle.json    # 直连 build_preview_html.py --motion-preset 的字幕配置
├── preview-frames/      # 4~5 张成片基准帧（check_render_frames.py --max-frames 5）
├── assets/              # 打包自定义字体 / 音效 / BGM 实体文件
└── components/          # 纯净单风格、零业务硬编码、可通过 tsc --noEmit 的参数化组件
    ├── index.ts
    └── <组件文件>.tsx
```

生成后可运行 `python scripts/validate_motion_preset.py --preset-dir <目录> --node-modules .auto-cut-work/remotion/node_modules` 校验无断链与类型错误。
