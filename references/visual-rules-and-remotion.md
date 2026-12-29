# 第 3～4 步：视觉编排规范与 Remotion 渲染指南

本文件作为 `SKILL.md` 第 3 步（15 秒样片选风格）与第 4 步（正式渲染成片）的技术参考，确保最终成片严格落实**八条剪辑铁律**、数据驱动架构与画幅安全区规范。

---

## 1. 画幅、帧率与安全区规范

| 参数 | 横屏模式（默认 16:9） | 竖屏模式（用户指定 9:16） | 其他画幅（1:1 / 3:4 / 4:3 等） |
| :--- | :--- | :--- | :--- |
| 分辨率 | `1920 × 1080` | `1080 × 1920` | 按用户要求动态写入 `storyboard.json` |
| 帧率 (`fps`) | **优先匹配原视频帧率**（如 25/30/60fps；无法探测时默认 `30fps`） | 同左 | 同左 |
| 平台遮挡避让 | 四周保留约 `3.2%`～`5.5%` 边距 | **底部 20%（`384px`）与右侧 15%（`162px`）禁止放字幕与核心信息** | 由 `getSafeAreaPadding` 自适应 |
| 字幕基准位置 | 底部向上 `5.5%`（1080p 约 `60px`）居中 | 底部向上 `22%`（1920p 约 `422px`）居中（避开标题栏） | 竖向 `22%`，横向/方形 `5.5%` |
| 默认人物 PiP | 右上角正方形 `220×220px`（`top: 42, right: 42`） | 右上角正方形 `220×220px`（`top: 120, right: 48`） | 均由 `storyboard.json` 的 `pip` 配置动态驱动 |
| 中文字体栈 | `"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif`（可按风格叠加衬线/粗黑/等宽字体） | 同左 | 同左 |

> **统一原则**：以上基准位置与尺寸已在 `scripts/build_preview_html.py` 与 `templates/remotion-starter/` 中 1:1 保持同步，确保 HTML 预览与 Remotion 成片所见即所得。

---

## 1.5 通用动效铁律：「舞台先铺底，焦点随口走」（铁律 8 · 适用于一切题材与风格）

严防“为了卡时间戳把未讲到的元素隐藏，导致画面前几秒大片空白”的死板 PPT 病：

1. **构图先行（0.5 秒内铺底就位）**：只要提前出现不会破坏悬念，决定当前场景视觉平衡的主体元素应在开场瞬间全部就位，未讲到的部分先保持低调静默态（降低存在感），让画面从第一帧起就饱满平衡。
2. **焦点随口走（说到谁，动效点活谁）**：当时间轴精确进入某一项对应的字幕时间戳时，结合当前整体风格自主设计聚焦与引导动效把视线牵引过去，讲完后柔和退回稳态，让画面始终有主次与呼吸感。
3. **仅悬念/反转或局部指向标注才卡点弹出**：只有提前出现会“剧透”或干扰视线的元素，才严格卡在口播说出的那一帧弹出。

---

## 2. 用户动效库与参考视频协同规范

当用户同时或分别提供了**动效库**与**参考视频**时，严格遵循：**用户显式指令 > 参考视频中用户指定的维度 > 用户动效库 > 默认动效设计**。

### 2.1 用户动效库与 `motion-preset` 沉淀包识别及复刻接入（代码级复用，禁止盲猜重写）
- **目录扫描与确认策略**：
  - 用户已显式指定路径或压缩包 → 直接按指定的使用（压缩包如 `.zip/.tar.gz/.7z` 先只读解压到临时目录 `.preset-unpack/`，绝不修改原文件）。
  - 用户未指定，但扫到本 Skill 沉淀的标准 `motion-preset*`（内含 `motion-preset.json`）→ 自动采用为参考复刻来源，并**加粗提示用户**已参考该沉淀风格动效库。
  - 用户未指定，但扫到随机命名的疑似动效库目录或动效压缩包 → **加粗询问用户是否需要参考**，确认后再挂载；未扫到则静默跳过。
- **`motion-preset/` 标准风格包复刻（原目录严格只读）**：
  1. 先用 `read_file` 查看 `motion-preset/preview-frames/` 中的视觉基准快照，校准留白、光影与卡片密度；
  2. 将 `motion-preset/components/` 拷贝进 `.remotion-work/src/preset/`，读取 `motion-preset.json` 的 `catalog` 列表，直接 `import` 导出的主题壳、素材窗口载体、字幕、标注、动效与已有版式组件，仅替换新视频的 `storyboard.json`、新字幕、新关键词与新素材；新视频独有的新信息图形态则复用 `tokens` 与动效原语同风格延展；
  3. 拷贝 `motion-preset/assets/` 中的字体/BGM/自定义 SFX 资产；
  4. 生成第 3 步预览页时直接传入 `--motion-preset <预设目录>`，自动加载 `ref-subtitle.json` 与参考 BGM（含初始音量）。
- **其他自定义动效库接入**：
  - **Remotion / React 组件库（`.tsx/.ts`）**：直接导入其封装好的标题卡片、转场、高亮框或弹字组件。
  - **Lottie 动效（`.json`）**：在 Remotion 中通过 `@remotion/lottie` 按字幕时间戳精准驱动播放。
  - **带透明通道的动效视频/序列（`.webm` / ProRes 4444 `.mov` / PNG 序列）**：直接叠层合成；若为黑底/绿幕叠加素材，在 Remotion 中使用 `mixBlendMode: 'screen'` 或先用 FFmpeg 抠像后叠层。
  - **轻音效包（`.mp3/.wav`）**：在转场、弹字或官方图标出现帧同步挂载 `<Audio>`。

### 2.2 参考视频四步定量逆向拆解与 A/B 对照精修（若用户提供参考视频）
当用户指定参考视频时，先将其与“可用素材”隔离（**绝不挪用参考视频原画面**），使用 `scripts/analyze_ref_video.py` 执行高保真四步逆向复刻闭环，将定量参数写入 `storyboard.json` 的 `referenceStyle` 并生成 `参考视频风格分析.md`：

1. **第 1 步：生成带精确时间戳的关键帧图集与 `12fps` 动效分解条**（替代低效全片逐帧拆解，省 95% Token 且保留毫秒精度）：
   ```bash
   # ① 抽取切镜关键帧、精确时间戳（MM:SS.ms）、总览拼图 keyframes_sheet.jpg 并估算平均切镜间隔
   python scripts/analyze_ref_video.py keyframes --input <参考视频> --out-dir .ref-frames --max-frames 12

   # ② 针对 2~3 个典型动效/转场时间点生成 12fps 毫秒时间戳 4×3 动作分解条
   python scripts/analyze_ref_video.py strip --input <参考视频> --times 0.2,4.5,11.2 --window 0.9 --out-dir .ref-frames
   ```
2. **第 2 步：按时间顺序逐元素逆向解剖**：
   用 `read_file` 查看 `keyframes_sheet.jpg` 与 `motion_strip_*.jpg`，逐个拆解画面元素的：
   - **运动轨迹**：平移方向与像素幅度（如 `translateY(28px -> 0)`）、缩放（`0.92 -> 1.0`）、旋转、遮罩裁剪（`clipPath`）或模糊渐清（`blur(10px -> 0)`）；
   - **进场时刻与错峰节奏**：背景 → 标题 → 卡片 → 标签/图标之间的逐项延迟（`staggerMs`）；
   - **持续时长**：各元素从起动到落定所跨帧数/毫秒数（例如 `320ms` / `10 frames`）。
3. **第 3 步：精确提取字体排版、HEX 配色与缓动曲线（`Cubic-Bezier` / `spring`）**：
   - **字体与排版**：字体风格（无衬线/衬线/粗黑/等宽）、标题/副标题/正文/数字字号层级、字重（`700/800/900`）、行高、字距；
   - **配色与质感**：精确提取背景、卡片表面、主色、强调色、文字色 HEX，以及边框粗细、圆角半径、硬阴影/弥散阴影与底纹材质；
   - **缓动曲线映射**：将观察到的加减速曲线直接量化为 `Cubic-Bezier` 四元组（在 Remotion 中通过 `Easing.bezier(x1, y1, x2, y2)` 配合 `interpolate` 精准复现，带回弹则映射为 `spring({ damping, stiffness, mass })`）；
   - **六维度同步映射**：同时记录构图布局、字幕样式 CSS、画面标注形态与音频 SFX/BGM 风格，并按 `references/storyboard-schema.md` 模板输出人类可读表格 **`参考视频风格分析.md`**。
4. **第 4 步：Remotion 参数化复刻 + 左右 A/B 对照精修闭环**：
   - 将复刻风格直接写成 Remotion 纯净单风格参数化组件，渲染第 3 步前 15 秒复刻样片（`preview-style-1.mp4`）；
   - 运行 `compare` 将参考视频代表帧与我方复刻样片**同动效相位/同视觉维度**的帧拼成左右 A/B 对比图（不是死扣同一秒，而是对照“开场稳定帧 / 标题进场中段 / 证据标注帧 / 字幕同屏帧”）：
     ```bash
     python scripts/analyze_ref_video.py compare \
       --ref <参考视频> --ref-sec <参考典型秒数> \
       --gen preview-style-1.mp4 --gen-sec <复刻对应相位秒数> \
       --output .ref-frames/compare_ab_01.jpg
     ```
   - 用 `read_file` 亲眼核对左右对比图中的**底色色温、字号字重对比度、卡片圆角与阴影、动效位移与字幕质感**，有明显偏差立即原地修代码重渲（1～2 轮精修），达标后再把预览页发给用户！
   - 若用户对第 4 步完整成片满意并确认需要沉淀，再把这套精确的 `cubicBezier` / `spring` / 排版 / 配色与纯净组件全量沉淀进 `motion-preset*/`，下次剪视频直接代码级 1:1 复刻。

---

## 3. 真实官方图标与无版权素材获取规范

### 真实官方图标（铁律 3）
1. **本地已安装工具优先（全平台支持）**：
   - **Windows**：检索 `C:\Program Files\`、`C:\Program Files (x86)\`、`%LOCALAPPDATA%\Programs\` 及开始菜单快捷方式指向目录，提取官方 `.png` / `.svg` / `.ico` 图标（若为 `.ico` 可用 Python `Pillow` 转为高清 `.png`，必要时可从 `.exe` 资源提取高分图标）。
   - **macOS**：检索 `/Applications/<App>.app/Contents/Resources/`、`~/Applications/` 与 `/System/Applications/`（可查 `Info.plist` 的 `CFBundleIconFile` 字段），提取官方 `.icns` / `.png` / `.svg`（`.icns` 可直接用系统自带命令 `sips -s format png <icon.icns> --out <out.png>` 转为高清 `.png`）。
   - **Linux**：检索 `/usr/share/icons/hicolor/`（优先 `scalable/` 的 `.svg` 或 `512x512/`、`256x256/` 的 `.png`）、`/usr/share/pixmaps/`、`~/.local/share/icons/`、`/opt/`、`/var/lib/flatpak/exports/share/icons/` 及 `/snap/<tool>/current/`，也可解析 `.desktop` 文件的 `Icon=` 字段精确定位。
2. **本地未安装工具**：
   - 优先从软件官网、官方 Press/Brand Kit 或 `Simple Icons`（开源品牌 SVG 库）获取真实官方图标，存入 `assets/icons/`。
   - **严禁**使用 AI 随手画的仿制图标或无关通用图标替代。

### 高审美空镜与无版权 B-roll 选材规范（铁律 2 · 语义贴合 + 风格统一）
- **动态信息图与空镜/B-roll 两条腿走路**：数据、逻辑、对比、流程、清单与观点用 Remotion 信息图动效打透；情绪铺垫、故事场景、行业实景与视觉呼吸感段落，主动从 Pexels、Pixabay、Unsplash、Wikimedia Commons 精选高审美无版权商用空镜 / B-roll 存入 `assets/stock/`。
- **空镜 / B-roll 三条铁标准**：
  1. **强贴合文案语义**：画面主体必须精准呼应当前这句口播讲的事物、动作或情绪，严禁贴无关的土味营销号图库照（如 3D 大字 AI、绿光键盘挂铁锁、地球夜景、机房服务器等）；
  2. **强统一视频整体风格**：所选素材的**色调冷暖、明暗基调、构图极简/浓郁质感、横竖画幅**必须与当前视频整体风格一致，接入 Remotion 后配合契合本片风格的轻调色/柔光遮罩/窗口载体与缓慢推拉运镜，绝不出现“视频很精致但插进来的 B-roll 画风突兀”的割裂感；
  3. **严禁水印与低清模糊**：只选高清无水印素材。

---

## 4. Remotion 数据驱动架构与核心组件规范

在工作目录的临时渲染子目录（`.remotion-work/`）初始化工程时，**必须优先复用本 Skill 内置的数据驱动模板 `templates/remotion-starter/`**，严禁手写写死分辨率、帧率、总帧数或重复编写容易出错的基础组件：

- `templates/remotion-starter/src/Root.tsx`：通过 `calculateMetadata` 从 `storyboard.json` 动态计算 `width`、`height`、`fps` 和 `durationInFrames`。
- `templates/remotion-starter/src/utils/timing.ts`：提供 `secToFrameRange(startSec, endSec, fps)` 精确无缝计算每个 `<Sequence>` 的 `from` 与 `durationInFrames`（使用 `Math.round(end * fps) - Math.round(start * fps)` 彻底消灭 1 帧闪烁/重叠），以及 `getSafeAreaPadding` 自动计算横竖屏安全区。
- `templates/remotion-starter/src/components/SubtitleBar.tsx`：纯技术底座字幕容器（零预设皮肤），负责时间轴精确同步、行尾标点清理、横竖屏安全区定位、自动换行与关键词分段，具体视觉样式完全由本片自由设计传入。
- `templates/remotion-starter/src/components/SpeakerPiP.tsx`：完整实现 `PiPConfig`（四角位置、三种形状、自定义尺寸与安全区避让）。
- `templates/remotion-starter/src/components/MediaHighlight.tsx`：纯坐标锚点容器（零形态暗示、零预设皮肤），保证随素材缩放容器不偏移，具体动态视觉引导形态 100% 由模型自由创作。

### 4.1 录屏一上来即推近操作处（铁律 4）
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

### 4.2 结合通篇文案「克制按需标注」& 框体互斥（铁律 5 · 拒绝多余乱标）

**核心原则**：是否标注由模型结合通篇文案与画面语境自主判断，**绝不是每个页面、每个素材都要标注**。仅当文案确需指向画面局部重点、或标注能真正帮观众看清信息时，先运行 `scripts/locate_frames.py` 用 `read_file` 读出精确局部坐标 `{ x, y, w, h }` 再做克制标注；若画面本身已完整清晰表达意图，绝不画蛇添足乱加框或遮挡主体。

- **防偏移核心规则**：
  1. 标注层 `<MediaHighlight />` **必须挂载在素材同一个 `transform: scale(...)` 容器内部**，保证录屏推近（Zoom-in）时标注死死咬住目标不跑偏。
  2. 同一场景内切换不同录屏片段时，每个 `<OffthreadVideo startFrom={...} />` **必须包裹在独立的 `<Sequence from={...}>` 中**，确保内部帧号归零，严禁三元切换导致 `startFrom + 当前帧` 叠加跑偏。
  3. 任何动态标注及其附带说明（如有）均不得超出容器被裁切、不得遮挡画面核心正文。

#### 画面本体标注的自由动态创作原则（零预设、零列举、零禁止）
- **完全按文案与风格自主生成**：若有参考视频或动效库，忠实复刻其标注方式；无参考时，不预设、不列举也不禁止任何具体视觉形态，完全由模型根据当前文案内容、画面构图与视频风格气质，充分发挥 Remotion 实时动态渲染能力自主设计最有效的标注形态与动效。
- **5 套预览风格各自独立 + 终版成片内部统一**：第 3 步的 5 套 15 秒候选风格各自独立设计贴合自身风格的动态标注表现，避免雷同；用户拍板后，同一条完整成片内部保持统一视觉语言。
- **互斥校验**：所有 `<MediaHighlight />` 必须通过**严格互不重叠**的 `<Sequence from={from} durationInFrames={durationInFrames}>` 挂载，渲染前由 `validate_storyboard.py` 校验 `nextBox.startSec >= prevBox.endSec`。
- **同步文字列表单点高亮**：若旁边配有解说文字清单，强调哪一行只点亮该行，其余行弱化（如 `opacity: 0.35`）。

### 4.3 人物画中画（PiP）可自定义组件（铁律 6）
直接使用 `templates/remotion-starter/src/components/SpeakerPiP.tsx`，完整支持以下 `PiPConfig`：
```tsx
export interface PiPConfig {
  enabled: boolean;                                      // 纯口播为 false，出镜默认 true
  position: 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left';
  shape: 'square' | 'rounded' | 'circle';                // 默认 square
  size: number;                                          // 默认 220
}
```
- `borderRadius` 映射：`square -> 10px`，`rounded -> 24px`，`circle -> 50%`。
- 当用户在提示词里明确要求（如“头像放左下角圆形”或“不要头像”）时，直接覆写 `storyboard.json` 中的 `pip` 对象（并由 `validate_storyboard.py` 核验落位）。

### 4.4 零预设自由设计：视觉风格、动效、候选字幕与 15 秒 HTML 预览渲染（铁律 1 & 2）

#### 1) 零样式预设、拒绝廉价模板、严禁换皮敷衍
先读 `口播字幕文件.srt` 判断解说方向、情绪与受众，**每次都从当前题材从零构思 5 套独立视觉方案与 5 款差异化字幕方案（不做任何默认配色、默认明暗、默认字幕款式或默认动效手法的限制与暗示）**：
- **代码级防换皮硬约束 + 全片一致**：开场与实证场景必须拆分为 5 个独立布局组件（去色成黑白线框图仍一眼可辨）；用户选定后，**15 秒之后的全片中后段场景也必须延续该套风格的构图语法与动态质感，严禁前 15 秒精装、15 秒后退化成换皮模板**。
- **画面饱满与持续动态**：主舞台禁止上下大片留白挤成干瘪横条，每个镜头进场后必须包含克制的持续呼吸动态，杜绝进场即定格的 PPT 感。
- **发预览前与成片后双阶段强制自动抽帧自检**：使用 `scripts/check_render_frames.py` 分别在第 3 步样片与第 4 步全片渲染后批量抽帧并用 `read_file` 逐帧亲眼验收，不合格原地返工重渲并透明汇报自查次数与修复清单。

5 套视觉方案必须在以下 **4 个维度** 真正拉开肉眼可辨的差异：
1. **空间构图与视觉重心不同**：五套方案的画面分区比例、主次留白与视线动线不能雷同；
2. **信息表达与文字动效机制不同**：每套方案独立设计文字出场、重点强调与数据/观点呈现的动效语言；
3. **动画节奏与物理缓动气质不同**：五套方案在运动速度、弹性张力与镜头转场手感上呈现截然不同的节奏性格；
4. **素材载体包装与材质肌理不同**：画布底纹、边界质感、光影层次与真实素材的封装形态各自成体系。

#### 2) 5 款候选字幕样式完全自由设计（通过 `preview_subtitles.json` 驱动预览与成片 1:1 一致）
本 Skill **不预设、不暗示任何默认字幕款式**。无参考时由模型根据本片题材与风格自由原创 **5 款**差异化候选字幕（有参考视频/动效库时将参考字幕置顶第 1 位，再自由原创 **4 款**供对比），写入 `preview_subtitles.json` 传给 `build_preview_html.py`：
```json
[
  {
    "id": "<自定义英文标识>",
    "name": "<中文名称>",
    "badge": "AI 原创",
    "desc": "<简短设计说明>",
    "keywordHighlight": true,
    "keywordColor": "<可选强调色>",
    "css": "<完整字幕 CSS，预览页直接 1:1 实时渲染>"
  }
]
```
Remotion 成片渲染时直接用 `SubtitleBar` 组件（通过 `boxStyle` / `keywordStyle` / `renderSubtitle`）1:1 复现用户选中的那一款字幕设计。

#### 3) 第 3 步前 15 秒渲染与 HTML 生成命令
Remotion 入口组件接收解耦 Props：`{ themeId, subtitleStyleId, hideSubtitle, highlightKeywords, storyboard, subtitles }`。第 3 步按实际帧率仅渲染前 15 秒（例如 `fps=30` 用 `--frames=0-449`，`fps=60` 用 `--frames=0-899`）且置 `hideSubtitle: true`：
```bash
# 按实际 fps 渲染前 15 秒样片（5 套风格，以 30fps 为例，60fps 则为 0-899）
npx remotion render src/index.ts MainVideo preview-style-1.mp4 --frames=0-449 --props=props-1.json --codec=h264 --pixel-format=yuv420p
npx remotion render src/index.ts MainVideo preview-style-2.mp4 --frames=0-449 --props=props-2.json --codec=h264 --pixel-format=yuv420p
npx remotion render src/index.ts MainVideo preview-style-3.mp4 --frames=0-449 --props=props-3.json --codec=h264 --pixel-format=yuv420p
npx remotion render src/index.ts MainVideo preview-style-4.mp4 --frames=0-449 --props=props-4.json --codec=h264 --pixel-format=yuv420p
npx remotion render src/index.ts MainVideo preview-style-5.mp4 --frames=0-449 --props=props-5.json --codec=h264 --pixel-format=yuv420p

# 现场合成贴合本片文案与口吻的 1~2 首定制卡点 BGM（详见 references/bgm-guide.md）
python scripts/generate_bgm.py bgm_score_1.json --out bgm_ai_1.mp3

# 自动抽帧自检 5 条样片
python scripts/check_render_frames.py --video preview-style-1.mp4 --storyboard storyboard.json --prefix s1 --out-dir .render-check
python scripts/check_render_frames.py --video preview-style-2.mp4 --storyboard storyboard.json --prefix s2 --out-dir .render-check
python scripts/check_render_frames.py --video preview-style-3.mp4 --storyboard storyboard.json --prefix s3 --out-dir .render-check
python scripts/check_render_frames.py --video preview-style-4.mp4 --storyboard storyboard.json --prefix s4 --out-dir .render-check
python scripts/check_render_frames.py --video preview-style-5.mp4 --storyboard storyboard.json --prefix s5 --out-dir .render-check

# 生成交互式预览选型页（传入本片原创的 5 款 preview_subtitles.json 与定制卡点 --ai-bgm；若复刻 motion-preset 追加 --motion-preset <目录>）
python scripts/build_preview_html.py \
  --styles-json preview_styles.json \
  --subtitle-styles-json preview_subtitles.json \
  --srt 口播字幕文件.srt \
  --topic "<解说方向>" \
  --aspect 16:9 \
  --ai-bgm "<定制卡点曲名>=bgm_ai_1.mp3" \
  --keywords "<本片关键词1,关键词2,关键词3>" \
  --duration 15 \
  --output 风格与字幕预览.html
```
用户选定后，第 4 步将 `preview_selection.json` 的配置写入 `props-final.json`（`hideSubtitle: false`）渲染完整全片！

- **常见高阶 Remotion 信息图组件方向**（按全品类口播语义自由创意组合，用 `spring` 驱动交错入场，不限于以下示例）：
  1. **数据与趋势**：动态柱状图 / 折线图 / 进度条 / 大数字跳动与划价冲击卡。
  2. **对比与评测**：双栏/多栏撞色 VS 对比卡、参数对比表。
  3. **时间线与流程**：动态时间轴、步骤流程图、因果节点连线。
  4. **清单与矩阵**：2～4 列并列图标/标签矩阵、逐条解锁高亮清单、思维导图。
  5. **金句、故事与互动**：杂志感引用金句卡、聊天气泡还原、评论区投票/互动卡片。
  6. **真实素材窗口**：将用户提供的图片、视频（含录屏）或文档素材包装成契合当前风格的精致窗口，并支持局部推近与画面标注。

### 4.5 多版式灵活编排（铁律 7）
严禁全片套用同一套死板模板（既不许全片网图撑满，也不许机械地每屏都是左 2/3 网图 + 右 1/3 小字）。主舞台（由 `getSafeAreaPadding` 避开 PiP 头像与底部字幕区）应根据每句口播的逻辑在以下构图间自由切换：

| 版式标识 (`layout`) | 适用场景 | 构图与动效要点 |
| :--- | :--- | :--- |
| `infographic-stage` | 概念、数据、价格、警示、清单讲解（高频主力） | 左侧/居中大主舞台渲染高视觉冲击力信息图卡片（图表、大数字、逐条解锁清单），大字号清晰易读 |
| `vs-compare` | 两方优劣、前后对比 | 主舞台左右双栏撞色卡片 + 中间 `VS` 弹性徽章 |
| `card-matrix` | 多地区、多工具、多平台罗列 | 2～4 张等宽卡片横向交错弹入（配真实官方图标或国别标签） |
| `evidence-focus` | 展示用户提供的图片、视频（含录屏）或文档素材 | 精致窗口化包装 + 第一时间推近聚焦与画面标注：**素材已明显展现口播内容时直接居中独立展示，不画蛇添足加旁白动效**；仅在素材不足以表达全部要点时，采用**约 2/3 素材窗 + 1/3 炫酷文字动效（左右可互换）**补充解说 |
| `full-speaker` | 开场破冰、结尾总结、评论区互动 | 切回真人全屏口播，叠加轻巧互动标签/投票卡片 |
| `split-top`（竖屏） | 竖屏 9:16 下的信息图与素材解说 | 中上部信息图/证据窗口 + 下部安全区内高亮要点与字幕，避开底部 20% 与右侧 15% 遮挡区 |

---

## 5. 动效音效（SFX）、BGM 闪避与通用兼容封装

### 5.1 实时动态动作音效规范（优先内置 `scripts/sfx/render_sfx.py` 合成引擎）
在未提供自定义音效包时，**优先使用本 Skill 内置的零依赖实时动态音效合成引擎 `scripts/sfx/render_sfx.py`**（源自 MIT 开源项目 `Shouzhuo-SFX-skill`，详见 [references/sfx-guide.md](./sfx-guide.md)）：

1. **看动画源码实时合成（拒绝死板贴固定录音）**：
   - 读取本片 Remotion 场景中的真实切镜时间、卡片弹入、推近、逐字打字与标注框锁定时间，结合对应的 `cubic-bezier` / `spring` 缓动曲线与移动方向（`ltr` / `rtl`），写出 `sfx_actions.json`（严格遵守：主力基底层 `whoosh`/`click`/`type` 占 70%–85%，高频中和层 `select` ≤ 25%–30%）；
   - 运行合成命令生成 48kHz 立体声 WAV 音轨（第 3 步前 15 秒样片即需生效）：
     ```bash
     python scripts/sfx/render_sfx.py sfx_actions.json --out .remotion-work/public/sfx_mix.wav
     ```
2. **在 Remotion 顶层一键挂载**：
   ```tsx
   import { Audio, staticFile } from 'remotion';
   // 音量控制在 0.30~0.42（约 -12dB ~ -16dB），清晰抓耳不盖过 -17 LUFS 口播人声
   <Audio src={staticFile('sfx_mix.wav')} volume={0.36} />
   ```
3. **灵活扩展与关闭**：
   - 若本片需要特殊氛围音效（如低频重击、快门声等），可自由按需补充 `@remotion/sfx` 或本地自定义音效；
   - 若用户明确说“不要音效”，则全部关闭。

### 5.2 BGM 闪避与通用兼容封装

若用户在 `preview_selection.json` 中启用了 BGM，直接读取其中的 `bgm_path`（音频绝对路径）与 `bgm_volume_db`（按用户滑块自动换算的分贝值，默认 `-18dB`），在 Remotion 导出无 BGM 成片 `raw_render.mp4` 后，使用 FFmpeg 一步完成 **BGM 自动人声闪避（Sidechain Compress）+ 通用编码封装**：

```bash
# 将 <BGM_PATH> 与 <BGM_VOLUME_DB> 替换为 preview_selection.json 中的 bgm_path 与 bgm_volume_db（如 -18）
ffmpeg -y -i raw_render.mp4 -stream_loop -1 -i "<BGM_PATH>" \
  -filter_complex "[1:a]volume=<BGM_VOLUME_DB>dB[bgm];[bgm][0:a]sidechaincompress=threshold=0.02:ratio=6:attack=50:release=300[ducked];[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]" \
  -map 0:v -map "[aout]" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart \
  最终成片-video.mp4
```

若无需 BGM，Remotion 渲染时直接指定 `--codec=h264 --pixel-format=yuv420p`，确保所有手机、微信、剪映与平台 100% 正常播放。
