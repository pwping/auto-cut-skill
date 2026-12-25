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

1. **抽帧观察（FFmpeg 辅助）**：若无法直接读取完整视频，可每 2 秒或按场景切换抽取关键帧供视觉分析：
   ```bash
   mkdir -p .ref-frames
   ffmpeg -y -i <参考视频> -vf "fps=0.5,scale=960:-1" .ref-frames/frame_%03d.jpg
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

### 无版权争议素材（铁律 2）
- 当当前工作目录缺少某段口播对应的画面素材时，仅从以下**明确无版权争议 / 可商用免版权**渠道检索并下载到 `assets/stock/`：
  - **视频 / 图片**：Pexels、Pixabay、Unsplash、Wikimedia Commons（核对 CC0 / MIT / 商用免署名许可）。
- **严禁**下载带水印的素材或来源不明的版权图片。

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

### 4.2 单点高亮 & 框体互斥（铁律 4 & 5）
- **铁律 4**：强调哪一行只高亮该行，其余行降低不透明度（如 `opacity: 0.35`）。
- **铁律 5**：所有高亮框/标注框必须通过**严格互不重叠**的 `<Sequence from={startFrame} durationInFrames={endFrame - startFrame}>` 挂载。渲染前校验：`nextBox.startFrame >= prevBox.endFrame`，确保上一个框完全卸载后下一个才出现。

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

### 4.4 拒绝“纯大字空画面”（铁律 2）
- 任何文字动效组件（如关键词弹入、要点卡片）都必须作为前景层叠放在**实拍 / 录屏 / 图片素材 / 视频素材**之上（可给底层素材叠加轻微暗角或毛玻璃遮罩提升文字对比度），严禁在纯黑/纯白背景上孤零零放一行大字。

### 4.5 多版式素材窗口与炫酷文字解说布局（铁律 8）
严禁全片 100% 全屏铺满素材，必须根据解说节奏与整体风格在以下版式间动态切换（同一视频至少交替使用 2～3 种版式）：

| 版式标识 (`layout`) | 适用场景 | 构图与动效要点 |
| :--- | :--- | :--- |
| `full` | 强视觉冲击、开场定调、深度录屏特写 | 素材全屏铺满，仅在必要时刻使用 |
| `split-left` | 边看案例/截图/视频边拆解要点（横屏高频） | 左侧约 **2/3 区域**为带圆角/柔和投影的精致素材窗口，右侧 **1/3 区域**配合炫酷文字动效（弹入要点卡片、关键词高亮、进度序号）；底层配柔和微动态背景 |
| `split-right` | 与 `split-left` 交替使用，打破视觉疲劳 | 右侧约 **2/3 素材窗口** + 左侧 **1/3 动态文字解说** |
| `center-stage` | 重点界面展示、核心图表/卡片讲解 | 素材窗口精致居中悬浮（占画面约 65%–75%），配微妙景深阴影与高光细边框，上下或侧边叠加动效标题与标签 |
| `split-top`（竖屏） | 竖屏 9:16 下的窗口化解说 | 中上部素材窗口 + 下部安全区内动态文字解说卡片，避开平台底部 20% 遮挡区 |

- **窗口质感要求**：所有非全屏素材窗口应具备统一设计语言（如 `borderRadius: 20px`、柔和多层阴影 `boxShadow`、`1px solid rgba(255,255,255,0.14)` 微边框），配合底层柔和动态网格/流体渐变/模糊背景，避免生硬“黑边贴图感”。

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
