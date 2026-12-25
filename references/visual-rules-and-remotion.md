# 阶段 3：视觉编排规范与 Remotion 渲染指南

本文件作为 `SKILL.md` 阶段 3 的技术参考，确保最终成片严格落实七条剪辑铁律与画幅安全区规范。

---

## 1. 画幅与安全区规范

| 参数 | 横屏模式（默认 16:9） | 竖屏模式（用户指定 9:16） |
| :--- | :--- | :--- |
| 分辨率 / 帧率 | `1920 × 1080` @ `30fps` | `1080 × 1920` @ `30fps` |
| 平台遮挡避让 | 四周保留 `60px` 边距 | **底部 20%（`384px`）与右侧 15%（`162px`）禁止放字幕与核心信息** |
| 字幕基准位置 | 底部向上 `72px`～`100px` 居中 | 底部向上 `410px`～`470px` 居中（避开标题栏） |
| 默认人物 PiP | 右上角正方形 `220×220px`（`top: 40, right: 40`） | 右上角正方形 `220×220px`（`top: 120, right: 48`，避开顶部状态栏与中下部交互栏） |
| 中文字体栈 | `"Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif` | 同左 |

---

## 2. 用户动效库与参考视频协同规范

当用户同时或分别提供了**动效库**与**参考视频**时，严格遵循：**用户显式指令 > 参考视频中用户指定的维度 > 用户动效库 > 默认动效设计**。

### 2.1 用户动效库接入与复用
若工作目录或用户指定路径下存在动效库，优先直接复用其中的资产：
- **Remotion / React 组件库（`.tsx/.ts`）**：直接导入其封装好的标题卡片、转场、高亮框或弹字组件。
- **Lottie 动效（`.json`）**：在 Remotion 中通过 `@remotion/lottie` 按字幕时间戳精准驱动播放。
- **带透明通道的动效视频/序列（`.webm` / ProRes 4444 `.mov` / PNG 序列）**：直接叠层合成；若为黑底/绿幕叠加素材，在 Remotion 中使用 `mixBlendMode: 'screen'` 或先用 FFmpeg 抠像后叠层。
- **轻音效包（`.mp3/.wav`）**：在转场、弹字或官方图标出现帧同步挂载 `<Audio>`。

### 2.2 参考视频风格拆解（若用户提供参考视频）
当用户指定参考视频时，先将其与“可用素材”隔离（**绝不挪用参考视频原画面**），再按以下流程提取风格参数写入 `storyboard.json` 的 `referenceStyle`：

1. **两级精准抽帧观察（FFmpeg 辅助；若模型支持直读视频则优先直读）**：
   - **第 1 级：场景切换检测（抓全片切镜点 + 配色/字体/版式 + 算节奏）**：
     ```bash
     mkdir -p .ref-frames
     # 自动抓出每次画面切换的关键帧（同时输出时间戳可估算平均切镜频率）
     ffmpeg -y -i <参考视频> -vf "select='gt(scene,0.25)',scale=960:-1" -vsync vfr .ref-frames/scene_%03d.jpg
     ```
   - **第 2 级：局部 `10fps` 动效连拍动作条（看清文字动效、弹入、划线与转场过程）**：
     挑出参考视频中出现文字动效、卡片入场或转场的典型时间点 `T`（约 `0.8s` 窗口），以 `10fps` 连抽 8 帧拼成 `4×2` 连环画动作条，一眼看清逐字弹出、上滑淡入、Spring 缩放回弹或荧光笔横扫轨迹：
     ```bash
     ffmpeg -y -ss <T-0.2> -t 0.8 -i <参考视频> -vf "fps=10,scale=640:-1,tile=4x2" -frames:v 1 -update 1 .ref-frames/motion_strip_1.jpg
     ```
2. **六维度风格映射表**（用户指定哪些维度就只覆盖哪些；未指定则全量拆解）：
   - **动效与转场**：映射到 Remotion `spring` 阻尼/刚度、元素入场方式（弹入/上滑/打字机）、转场类型及标注框样式（荧光笔/发光框/聚光灯暗化）。
   - **剪辑节奏**：统计平均切镜间隔（秒），指导分镜拆分的画面切换频率与开头黄金 3 秒设计。
   - **配色与质感**：提取主色、强调色、背景暗角、毛玻璃/卡片圆角与阴影参数。
   - **字体与字幕样式**：提取字重、颜色、描边/阴影/底条与关键词变色放大规则。
   - **构图与人物布局**：参考人物画中画位置、边框样式或分屏比例（若用户另有显式头像指令，仍以用户显式指令为准）。
   - **音频与轻音效**：参考 BGM 风格克制程度，以及弹字/转场是否叠加轻音效（SFX）。

---

## 3. 真实官方图标与无版权素材获取规范

### 真实官方图标（铁律 1）
1. **本地已安装工具优先（全平台支持）**：
   - **Windows**：检索 `C:\Program Files\`、`C:\Program Files (x86)\`、`%LOCALAPPDATA%\Programs\` 及开始菜单快捷方式指向目录，提取官方 `.png` / `.svg` / `.ico` 图标（若为 `.ico` 可用 Python `Pillow` 转为高清 `.png`，必要时可从 `.exe` 资源提取高分图标）。
   - **macOS**：检索 `/Applications/<App>.app/Contents/Resources/`、`~/Applications/` 与 `/System/Applications/`（可查 `Info.plist` 的 `CFBundleIconFile` 字段），提取官方 `.icns` / `.png` / `.svg`（`.icns` 可直接用系统自带命令 `sips -s format png <icon.icns> --out <out.png>` 转为高清 `.png`）。
   - **Linux**：检索 `/usr/share/icons/hicolor/`（优先 `scalable/` 的 `.svg` 或 `512x512/`、`256x256/` 的 `.png`）、`/usr/share/pixmaps/`、`~/.local/share/icons/`、`/opt/`、`/var/lib/flatpak/exports/share/icons/` 及 `/snap/<tool>/current/`，也可解析 `.desktop` 文件的 `Icon=` 字段精确定位。
2. **本地未安装工具**：
   - 优先从软件官网、官方 Press/Brand Kit 或 `Simple Icons`（开源品牌 SVG 库）获取真实官方图标，存入 `assets/icons/`。
   - **严禁**使用 AI 随手画的仿制图标或无关通用图标替代。

### 无版权争议素材（克制按需使用，严禁土味拼图）
- **核心原则：优先用 Remotion 信息图动效表达概念、数据、对比、清单和结论，不要为了“填满画面”去乱贴无关网图**（严禁贴 3D 大字 AI、绿光键盘挂铁锁、地球夜景、机房服务器、咖啡配日历等过时营销号图库照）。
- 仅当口播明确涉及真实实景/人物/新闻场景时，才从 Pexels、Pixabay、Unsplash、Wikimedia Commons 精选高审美无版权商用素材存入 `assets/stock/`，严禁下载带水印图片。

---

## 4. Remotion 核心组件实现模式

在工作目录的临时渲染子目录（如 `.remotion-work/`）初始化 Remotion 工程后，按以下组件模式落实剪辑铁律：

### 4.1 录屏一上来即推近操作处（铁律 3）
切入录屏的前 10–15 帧内平滑推近到目标操作焦点 `(focusX%, focusY%)`：

```tsx
import { OffthreadVideo, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

export const ZoomScreen: React.FC<{
  src: string;
  focusX: number; // 0-100 百分比
  focusY: number; // 0-100 百分比
  zoom?: number;  // 默认 1.55
}> = ({ src, focusX, focusY, zoom = 1.55 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const progress = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const scale = interpolate(progress, [0, 1], [1.1, zoom]);

  return (
    <div style={{ width: '100%', height: '100%', overflow: 'hidden' }}>
      <OffthreadVideo
        src={src}
        style={{
          width: '100%',
          height: '100%',
          objectFit: 'cover',
          transformOrigin: `${focusX}% ${focusY}%`,
          transform: `scale(${scale})`,
        }}
      />
    </div>
  );
};
```

### 4.2 素材画面本体标注 & 框体互斥（铁律 5 · 严禁漏标）

**强制定位流程**：当口播讲到截图/录屏里的某个具体按钮、下拉菜单、金额或代码行时，写代码前必须先用 `read_file` 查看该截图（或用 FFmpeg 抽取该秒的录屏帧）定位目标的百分比坐标 `{ x, y, w, h }`，**绝不允许只在旁边的文字卡片里高亮而让素材画面本身光秃秃无标注**。

- **防偏移核心规则**：
  1. 标注层 `<MediaHighlight />` **必须挂载在素材同一个 `transform: scale(...)` 容器内部**，保证录屏推近（Zoom-in）时标注死死咬住目标不跑偏。
  2. 同一场景内切换不同录屏片段时，每个 `<OffthreadVideo startFrom={...} />` **必须包裹在独立的 `<Sequence from={...}>` 中**，确保内部帧号归零，严禁三元切换导致 `startFrom + 当前帧` 叠加跑偏。

#### 5 种画面本体标注样式（按视频风格与内容自动匹配）

| 样式 (`style`) | 最佳适用内容 | 视觉与动效实现要点 |
| :--- | :--- | :--- |
| `hand-drawn-circle` | 下拉菜单选项（如“简体中文”）、关键按钮、核心价格 | SVG 椭圆配合 `strokeDashoffset` 动画，一笔顺滑手绘圈出目标（高饱和红 `#EF4444` 或亮黄 `#FACC15`），亲和力强 |
| `pill-capsule` | 软件设置项、UI 控件、菜单栏条目 | 亮红/亮黄圆角胶囊边框 + 轻微呼吸脉冲（`scale: 1 ↔ 1.03`）+ 可选浮动指向小胶囊标签（如 `👆 语言切换`） |
| `spotlight-dim` | 复杂界面、满屏设置页、代码单行聚焦 | 目标框设 `boxShadow: "0 0 0 9999px rgba(17,24,39,0.52)"`，瞬间把周围压暗 50%，**只留目标区 100% 亮白聚焦** |
| `highlighter-sweep` | 邮件正文、文章句子、文档条款、代码单行 | 半透明荧光黄/绿底条（`mixBlendMode: "multiply"`）从左到右快速横扫划重点（`width: 0% → 100%`） |
| `magnifier-pop` | 极小字号细节、看不清的菜单文字 | 将目标区域局部裁切放大 `1.6x–2.0x` 悬浮弹出，配利落描边与偏移阴影 |

#### Remotion 通用画面标注组件模板（支持互斥 `<Sequence>`）
```tsx
export type HighlightStyle =
  | "hand-drawn-circle"
  | "pill-capsule"
  | "spotlight-dim"
  | "highlighter-sweep"
  | "magnifier-pop";

export const MediaHighlight: React.FC<{
  x: number; y: number; w: number; h: number; // 相对素材容器的百分比 0-100
  styleType: HighlightStyle;
  color?: string;
  label?: string;
}> = ({ x, y, w, h, styleType, color = "#EF4444", label }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame, fps, config: { damping: 15, stiffness: 160 } });

  return (
    <div style={{ position: "absolute", left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, pointerEvents: "none", zIndex: 20 }}>
      {styleType === "pill-capsule" && (
        <div style={{
          width: "100%", height: "100%", borderRadius: 999,
          border: `4px solid ${color}`,
          backgroundColor: "rgba(250, 204, 21, 0.16)",
          boxShadow: `0 0 0 4px rgba(239, 68, 68, 0.18)`,
          transform: `scale(${0.88 + p * 0.12})`, opacity: p,
        }} />
      )}
      {styleType === "spotlight-dim" && (
        <div style={{
          width: "100%", height: "100%", borderRadius: 12,
          border: `3.5px solid #FACC15`,
          boxShadow: "0 0 0 9999px rgba(17, 24, 39, 0.52)",
          opacity: p,
        }} />
      )}
      {styleType === "highlighter-sweep" && (
        <div style={{
          width: `${p * 100}%`, height: "100%", borderRadius: 6,
          backgroundColor: "rgba(250, 204, 21, 0.45)",
          mixBlendMode: "multiply",
        }} />
      )}
      {styleType === "hand-drawn-circle" && (
        <svg viewBox="0 0 200 80" preserveAspectRatio="none" style={{ width: "118%", height: "145%", marginLeft: "-9%", marginTop: "-22%", overflow: "visible" }}>
          <ellipse cx="100" cy="40" rx="92" ry="32" fill="none" stroke={color} strokeWidth="6" strokeLinecap="round"
            strokeDasharray="440" strokeDashoffset={440 * (1 - Math.min(1, p))} />
        </svg>
      )}
      {label && (
        <div style={{
          position: "absolute", top: -40, left: "50%", transform: `translateX(-50%) scale(${p})`,
          backgroundColor: color, color: "#FFF", fontSize: 18, fontWeight: 900,
          padding: "4px 14px", borderRadius: 999, whiteSpace: "nowrap", border: "2px solid #111827",
        }}>
          {label}
        </div>
      )}
    </div>
  );
};
```

- **互斥校验**：所有 `<MediaHighlight />` 必须通过**严格互不重叠**的 `<Sequence from={startFrame} durationInFrames={endFrame - startFrame}>` 挂载，渲染前校验 `nextBox.startFrame >= prevBox.endFrame`，确保上一个标注完全卸载后下一个才出现。
- **同步文字列表单点高亮**：若旁边配有解说文字清单，强调哪一行只点亮该行，其余行弱化（如 `opacity: 0.35`）。

### 4.3 人物画中画（PiP）可自定义组件（铁律 6）
```tsx
export interface PiPConfig {
  enabled: boolean;                                      // 纯口播为 false，出镜默认 true
  position: 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left';
  shape: 'square' | 'rounded' | 'circle';                // 默认 square
  size: number;                                          // 默认 220
}
```
- `borderRadius` 映射：`square -> 8px`（硬朗微倒角）或 `0px`，`rounded -> 24px`，`circle -> 50%`。
- 当用户在提示词里明确要求（如“头像放左下角圆形”或“不要头像”）时，直接覆写 `PiPConfig`。

### 4.4 默认清爽视觉体系与现代信息图组件库（铁律 1 & 2）
**严禁默认使用“深黑底 + 荧光蓝紫渐变”的暗沉 AI 模板**。除非用户或参考视频明确指定暗黑风，默认采用 **明亮编辑部 / 新粗野波普风（Editorial Neo-Brutalism）** 或 **清透 Bento 浅色风**：
- **画布底色**：温暖米白 `#FAF6EE` 或清透浅灰白 `#F8FAFC`（可叠极淡点阵/细网格纹理），与真人居家口播头像融为一体。
- **高对比功能色板**：品牌蓝 `#2563EB`、冲击黄 `#FACC15`、警示红 `#EF4444`、安全绿 `#22C55E`、深墨字色 `#111827`。
- **卡片质感**：清晰圆角（`16px–20px`）+ `2.5px solid #111827` 利落描边 + 偏移硬阴影（`6px 6px 0 #111827`）或干净多层柔光阴影；**左上角常驻顶部章节进度条**（如 `01 突发事件` → `02 核心原因`），底部采用高对比**黑底白字圆角胶囊字幕**。
- **必配的高级 Remotion 信息图组件类型**（随口播语义灵活选用，用 `spring` 驱动交错入场）：
  1. `BarChartCard`：动态增长柱状图/趋势图（讲能力提升、数据增长）。
  2. `PriceImpactCard`：超大字号数字/价格卡 + 动态红线划除原价（讲折扣、金额、核心数据）。
  3. `VsCompareCard`：左右红/绿双栏 VS 对比卡（讲产品/方案优劣对比）。
  4. `GridMatrixCard`：2～4 列并列图标/地区/平台卡片矩阵（讲波及范围、多工具介绍）。
  5. `StepChecklistCard`：逐条解锁的高亮规则/原因清单（讲到哪条点亮哪条，未讲到的保持暗灰占位）。
  6. `EvidenceWindowCard`：将用户提供的真实截图/邮件/录屏包装成带 macOS 三色顶栏的精致窗口，并支持局部推近与荧光标注。

### 4.5 多版式灵活编排（铁律 7）
严禁全片套用同一套死板模板（既不许全片网图撑满，也不许机械地每屏都是左 2/3 网图 + 右 1/3 小字）。主舞台（避开右上角 PiP 头像与底部字幕区）应根据每句口播的逻辑在以下构图间自由切换：

| 版式标识 (`layout`) | 适用场景 | 构图与动效要点 |
| :--- | :--- | :--- |
| `infographic-stage` | 概念、数据、价格、警示、清单讲解（高频主力） | 左侧/居中大主舞台渲染高视觉冲击力信息图卡片（图表、大数字、逐条解锁清单），大字号清晰易读 |
| `vs-compare` | 两方优劣、前后对比 | 主舞台左右双栏撞色卡片 + 中间 `VS` 弹性徽章 |
| `card-matrix` | 多地区、多工具、多平台罗列 | 2～4 张等宽卡片横向交错弹入（配真实官方图标或国别标签） |
| `evidence-focus` | 展示用户提供的真实截图、邮件、录屏 | 精致窗口化包装 + 第一时间推近聚焦核心区域 + 右侧或上方简洁结论卡 |
| `full-speaker` | 开场破冰、结尾总结、评论区互动 | 切回真人全屏口播，叠加轻巧互动标签/投票卡片 |
| `split-top`（竖屏） | 竖屏 9:16 下的信息图与素材解说 | 中上部信息图/证据窗口 + 下部安全区内高亮要点与胶囊字幕，避开底部 20% 与右侧 15% 遮挡区 |

---

## 5. 默认动效音效（SFX）、BGM 闪避与通用兼容封装

### 5.1 默认动效轻音效规范（未提供参考视频/动效库时生效）
在 Remotion 中通过 `<Sequence from={triggerFrame}><Audio src={...} volume={0.18} /></Sequence>` 按精确帧对齐触发，确保**克制不抢人声（`-16dB`～`-22dB`）**、仅在重点节点出现：
- **文字动效 / 关键词弹入**：短促清脆的 `pop` / `ding` 轻提示音。
- **真实官方图标 / 卡片弹出**：柔和 `click` / `bubble` 音效。
- **录屏推近 / 场景转场**：短促柔和的 `whoosh` 气流转场音。
- **单点高亮框切换**：细腻的 `tick` / 荧光笔轻划音。
- 音效来源优先使用本地素材或免版权商用音效（如 Freesound CC0 / Pixabay Audio），或通过 FFmpeg/Python 生成极简干净的合成提示音；若用户提示词要求“不要音效”，则全部关闭。

### 5.2 BGM 闪避与通用兼容封装

若需要叠加背景音乐（BGM），可在 Remotion 导出无 BGM 成片 `raw_render.mp4` 后，使用 FFmpeg 一步完成 **BGM 自动人声闪避（Sidechain Compress）+ 通用编码封装**：

```bash
ffmpeg -y -i raw_render.mp4 -stream_loop -1 -i bgm.mp3 \
  -filter_complex "[1:a]volume=-18dB[bgm];[bgm][0:a]sidechaincompress=threshold=0.02:ratio=6:attack=50:release=300[ducked];[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]" \
  -map 0:v -map "[aout]" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart \
  最终成片-video.mp4
```

若无需 BGM，Remotion 渲染时直接指定 `--codec=h264 --pixel-format=yuv420p`，确保所有手机、微信、剪映与平台 100% 正常播放。
