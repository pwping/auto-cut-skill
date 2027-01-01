# 视觉动效与 Remotion 工程实战指南

本文件补充 `SKILL.md` 第 3～4 步的 Remotion 工程落地要点，聚焦**把视频做活、把操作讲清、把音画做精致**。

---

## 1. 画幅、帧率与安全区

| 参数 | 横屏 `16:9` | 竖屏 `9:16`（手机录屏优先） | 其他画幅 |
| :--- | :--- | :--- | :--- |
| 分辨率 | `1920 × 1080` | `1080 × 1920` | 按用户要求动态配置 |
| 帧率 (`fps`) | 优先匹配原视频（探测不到默认 `30fps`） | 同左 | 同左 |
| 平台安全区 | 四周留白 `3.2%～5.5%` | **底部 `28%` 预留给字幕与平台遮挡区（正文卡片不得落入底部 `28%` 以防与字幕撞车），右侧留 `15%`** | `getSafeAreaPadding` 自适应 |
| 字幕基准位 | 底部向上 `5.5%` 居中 | 底部向上 `22%` 居中 | 竖向 `22%`，横向 `5.5%` |
| 字幕审美原则 | 清晰克制、优先单行、不抢主体画面 | 竖屏优先单行（提取字幕建议 `--max-chars 12`），避免多行大字压垮画面 | 轻盈易读、融入本片整体美术风格；不限定固定圆角或内边距数值，但避免厚重遮挡画面的巨型色块 |
| 中文字体栈 | `"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif` | 同左 | 同左 |

---

## 2. Remotion 工程底座复用

在 `.auto-cut-work/remotion/` 初始化工程时，直接复制并复用 `templates/remotion-starter/`：
- `src/Root.tsx`：用 `calculateMetadata` 动态读取画幅、帧率与总帧数。
- `src/utils/timing.ts`：用 `secToFrameRange(startSec, endSec, fps)` 无缝计算 `<Sequence>` 的 `from` 与 `durationInFrames`，消灭 1 帧闪烁或重叠。
- `src/components/SubtitleBar.tsx`：同步字幕、自动换行与关键词高亮（样式由本片设计传入，与预览页 1:1 一致）。
- `src/components/SpeakerPiP.tsx` / `src/components/MediaHighlight.tsx`：按需复用或直接自由定制。

---

## 3. 四大核心动态场景写法（拒绝静态 PPT）

### 3.1 视频/图片素材零偏差坐标系（`MediaStage` + `MediaAnchor` / `MediaHighlight`）
用户提供了操作录屏或图片素材时，**严禁截成静图**（视频必须用 `<OffthreadVideo>` 真实播放，并用独立 `<Sequence>` 包裹保证 `startFrom` 帧号准确）。

> **最常见的定位漂移根因（必须杜绝）**：
> 1. 直接给 `<OffthreadVideo>` 设置 `objectFit: 'contain'` 或 `'cover'`，再把标注挂在外层容器的 `left: x%; top: y%` 上——黑边留白或裁切会导致坐标系线性偏移；
> 2. 把 `transform: scale(...)` 写在 `<OffthreadVideo>` 自身上，却把标注挂在外层容器——镜头一放大，落点立刻飞走；
> 3. 把“焦点图形 + 旁挂说明文字”放在同一个 flex 盒里整体 `translate(-50%, -50%)`——文字宽度会把焦点图形整体往反方向拉偏几十像素！**必须使用 `0×0` 零尺寸 `<MediaAnchor x y>`，核心图形独立绝对居中于 `(0, 0)`，旁挂说明文字独立绝对定位从原点向外延伸**；
> 4. 给 `<MediaStage>` 自身加 `border`/`padding` 导致内部实际可用宽高小于传入的 `containerWidth`/`containerHeight`——装饰外壳（边框、圆角、阴影）应包在 `<MediaStage>` 外部！

**标准零偏差写法（复用 `templates/remotion-starter/src/components/MediaHighlight.tsx` 中的 `MediaStage`、`MediaAnchor`、`MediaHighlight`）**：
- `MediaStage` 仅负责**纯几何坐标对齐**（不预设任何动效形态）：内部舞台盒严格锁定为原素材真实像素比例 `mediaWidth / mediaHeight`，视频/图片在内部用 `objectFit: 'fill'` 铺满（0 变形、0 黑边），推近缩放施加在舞台盒本身；
- 所有点位/区域标注作为 `MediaStage` 的子元素放入 `<MediaAnchor x={...} y={...}>` 或 `<MediaHighlight x={...} y={...} w={...} h={...}>`，无论外框是手机壳还是桌面窗、无论 `contain` 还是 `cover`、无论怎么放大，原图坐标 `(x%, y%)` 与渲染落点误差恒为 **0 像素**。

```tsx
import { OffthreadVideo, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { MediaStage, MediaAnchor } from './components/MediaHighlight';

export const ActiveVideoClip: React.FC<{
  src: string;
  mediaWidth: number;
  mediaHeight: number;
  containerWidth?: number;
  containerHeight?: number;
  startFromSec?: number;
  playbackRate?: number;
  focusX?: number;
  focusY?: number;
  zoom?: number;
  muted?: boolean;
  children?: React.ReactNode; // 在此传入任意 <MediaAnchor> / <MediaHighlight>
}> = ({
  src,
  mediaWidth,
  mediaHeight,
  containerWidth,
  containerHeight,
  startFromSec = 0,
  playbackRate = 1,
  focusX = 50,
  focusY = 50,
  zoom = 1.0,
  muted = true,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const scale = zoom > 1 ? interpolate(p, [0, 1], [1.0, zoom]) : 1;

  return (
    <MediaStage
      mediaWidth={mediaWidth}
      mediaHeight={mediaHeight}
      containerWidth={containerWidth}
      containerHeight={containerHeight}
      zoom={scale}
      focusX={focusX}
      focusY={focusY}
    >
      <OffthreadVideo
        src={src}
        startFrom={Math.round(startFromSec * fps)}
        playbackRate={playbackRate}
        muted={muted}
        style={{ width: '100%', height: '100%', objectFit: 'fill' }}
      />
      {children}
    </MediaStage>
  );
};
```

### 3.2 双轨精准定位五步闭环（操作事件 + 语义重点内容，渲染前 100% 抓错）
凡是文案中说到的**操作事件**（点击、勾选、切换、输入触发等，写入 `clicks`）或文案重点强调、解释、提醒的**素材关键内容**（表单字段、核心数值、关键选项、提示区域、核心文字等，即使没有点击动作，写入 `highlights`），只要在素材图片或素材视频中真实出现，**必须按以下五步完成定位**（动效样式按本片需求自由设计，但坐标、时机与退场必须 100% 精确）：

> **全动效严格退场铁律（不限于点击，适用于所有局部提示、标注与前后交替动效）**：
> - 任意一次交互提示、局部高亮、弹出标签或同一视觉区域的先后动效，停留时长都须克制且在下一个动效触发前或画面切换前彻底退场，**严禁新旧动效同屏叠压残留**；
> - Remotion 渲染层可使用 `src/utils/timing.ts` 中的 `resolveExclusiveWindow(atSec, nextAtSec, preferredDurationSec, sceneEndSec)` 对任意动效窗口做硬截断，确保前一个动效在下一个到来之前干净退场、0 帧残留。
>
> **视觉引导形态完全开放（零限制、按本片语义自由创作）**：
> - `<MediaAnchor>` 与 `<MediaHighlight>` 只是纯几何锚点，不预设也不限制任何具体视觉形态；
> - 拒绝机械套用单一惯性样式，每支视频应结合自身题材、文案与整体美术气质，充分发挥 Remotion（SVG、遮罩、3D 透视、弹簧物理、排版动力学、局部特写等）的完整能力独立设计引导语言；同一支视频内也可在视觉和谐前提下按不同语义层次自由组合，不设任何条条框框。

1. **语义对齐与找准稳定帧（时间先于空间）**：
   - 从 `口播字幕词级.json` 读出说到该操作的精确时刻 `atSec`；
   - 对视频素材，先用时间轴扫描找到目标按钮**完全静止可见**的素材时刻 `mediaSec`（绝不在页面滑动转场、白屏加载、或已经切走的画面上打点）：
     ```bash
     python scripts/locate_frames.py --input <录屏.mp4> --scan-start 0 --scan-end 12 --scan-step 0.5 --out-dir .auto-cut-work/locate-grid
     ```
   - 通过调整该分镜的 `videoStartSec` / `playbackRate`（或拆分短分镜），确保公式严丝合缝：
     `mediaSec = videoStartSec + (atSec - sceneStartSec) * playbackRate`
2. **高精度网格测量（5% 细分网格 + 2% 局部放大精读）**：
   - 对图片或视频的精确 `mediaSec` 抽带 5% 细分标尺的高清网格图（同时记下返回的 `source_size: [mediaWidth, mediaHeight]` 写入 `.auto-cut-work/storyboard.json`）：
     ```bash
     python scripts/locate_frames.py --input <素材> --times <mediaSec> --out-dir .auto-cut-work/locate-grid
     ```
   - 遇到小按钮、小复选框、表单输入行或密集键盘/列表时，**必须加 `--crop x,y,w,h` 做局部放大精读**（2% 步进原图绝对坐标，误差 ≤ ±0.5%）：
     ```bash
     python scripts/locate_frames.py --input <素材> --times <mediaSec> --crop 10,65,80,30 --out-dir .auto-cut-work/locate-grid
     ```
3. **渲染前硬校验（统一数据驱动，严禁 TSX 硬编码绕过校验）**：
   - 所有定位坐标必须统一写入 `.auto-cut-work/storyboard.json` 并由 Remotion 组件直接读取，**严禁在 `.tsx` 中手写未经核验的硬编码坐标**；
   - 使用 `<MediaStage>` 时务必传入外框精确像素 `containerWidth`、`containerHeight` 与原素材显示尺寸 `mediaWidth`、`mediaHeight`（`locate_frames.py` 与 `validate_storyboard.py` 已自动处理手机录屏 `rotation` 和图片 `EXIF` 旋转）；
   - 若视频中目标元素正在滑动或停留 `< 0.8s`，先通过拆分 `<Sequence>` 或短暂定格/降速让目标稳定呈现，确保定格帧与 `mediaSec` 为同一帧。
   ```bash
   python scripts/validate_storyboard.py --storyboard .auto-cut-work/storyboard.json
   ```
4. **渲染前十字准星回绘核验（最关键的零成本抓错关卡）**：
   - 批量回绘全片所有 `clicks` / `highlights` 到原素材精确 `mediaSec` 帧上（单帧微调也可用 `--mark x,y --mark-label "..."` 秒级核验）：
     ```bash
     python scripts/locate_frames.py --verify-storyboard .auto-cut-work/storyboard.json --out-dir .auto-cut-work/locate-verify
     ```
   - 用 `read_file` 亲眼核验 `verify_sheet_*.jpg`（看不清的细节再读单张图）：**红点十字准星必须正中目标按钮/输入框/文字中心，且当前帧确实是目标页面**。哪怕有一处偏了或处于转场中间，立即修正坐标或 `videoStartSec` 并重跑核验，直到 100% 精准才允许启动 Remotion 渲染！
5. **渲染后成片触发帧复检**：
   - 渲染完毕后，运行 `python scripts/check_render_frames.py --video <成片> --storyboard .auto-cut-work/storyboard.json --only-targets --contact-sheet`，用 `read_file` 确认最终成片中每一个定位点都分毫不差。

### 3.3 人物出镜编排（仅守单路视频源底线）
- 全片**只挂载唯一一路口播人物视频源**，严禁叠第二路造成重影、闪帧或双音轨；确保不遮挡核心内容与字幕。
- 画面大小、位置、形状、进退场节奏与移动次数不设固定公式，完全由模型结合当前口播情绪、章节转折与构图重心自由导演（用户有明确指令则优先服从）。

### 3.4 词级口播同步节奏与视觉创作自由度
- **动效紧跟口播语义走**：严禁在场景开头用固定 stagger 延迟把一整段口播提到的所有要素一次性提前弹完、导致后半段变成死界面干等文案说完！
- **表现手法完全开放**：读取 `.auto-cut-work/口播字幕词级.json` 中的词级时间戳（可按需复用 `getActiveCueIndex(currentSec, cueStartSecs)` 等辅助工具），让每一次视觉变化都贴合口播节奏与情绪呼吸。最大限度利用 Remotion 的完整渲染能力，按内容需要自由决定节奏疏密、镜头语言与信息图动效，不死卡固定秒数或固定套路。
- **真实官方图标与无版权素材**：提到软件/平台尽量提取本机或官方真实图标（存 `assets/icons/`）；缺素材段落优先做高审美动态信息图/花字，或从 Pexels / Pixabay / Unsplash 选取色调统一的无水印高清素材（存 `assets/stock/`）。
- **隐私脱敏**：若录屏中有真实邮箱、手机号、价格、住址等敏感信息，在视频同一缩放容器内贴稳静止模糊/色块遮罩。

---

## 4. 参考视频与动效库复用（有参考才执行）

- **标准 `motion-preset*` 复刻**：原目录只读。先 `read_file` 看 `preview-frames/`，拷贝 `components/` 至 `.auto-cut-work/remotion/src/preset/` 直接复用组件并替换新文案与素材，预览页传 `--motion-preset <目录>`。
- **参考视频逆向复刻**（绝不挪用原片画面）：
  1. `python scripts/analyze_ref_video.py keyframes --input <参考视频> --out-dir .auto-cut-work/ref-frames --max-frames 12`
  2. `python scripts/analyze_ref_video.py strip --input <参考视频> --times <典型秒数> --window 0.9 --out-dir .auto-cut-work/ref-frames`
  3. 用 `read_file` 观察配色 HEX、字体层级、切镜节奏与缓动曲线，在 Remotion 中复刻出 20 秒样片，再用 `analyze_ref_video.py compare` 左右对照微调。

---

## 5. 20 秒预览页、实时 SFX 与音频混音

### 5.1 实时动作音效（`Shouzhuo-SFX`）
根据 Remotion 动画时间点写 `.auto-cut-work/sfx_actions.json`（详见 [sfx-guide.md](./sfx-guide.md)），合成并挂载在顶层（音量 `0.30～0.42`，不盖人声）：
```bash
python scripts/sfx/render_sfx.py .auto-cut-work/sfx_actions.json --out .auto-cut-work/remotion/public/sfx_mix.wav
```

### 5.2 生成 20 秒精做样片与交互式预览页
只渲染 **1 套最合适的 20 秒样片**（`hideSubtitle: true`），搭配 **3 款差异化候选字幕**（`.auto-cut-work/preview_subtitles.json`）与 **定制/内置 BGM**：
```bash
# 以 30fps 为例，20 秒为 0-599 帧（60fps 为 0-1199）
npx remotion render src/index.ts MainVideo ../preview-style-1.mp4 --frames=0-599 --props=props-preview.json --codec=h264 --pixel-format=yuv420p

# 可选：现场合成 1 首贴合本片的定制卡点 BGM（详见 references/bgm-guide.md）
python scripts/generate_bgm.py .auto-cut-work/bgm_score_1.json --out .auto-cut-work/bgm_ai_1.mp3

# 生成 20 秒审片页（单套样片 + 3 款字幕实时切换 + BGM 试听与音量调节）
python scripts/build_preview_html.py \
  --styles-json .auto-cut-work/preview_styles.json \
  --subtitle-styles-json .auto-cut-work/preview_subtitles.json \
  --srt 口播字幕文件.srt \
  --topic "<解说方向>" \
  --aspect 9:16 \
  --ai-bgm "<定制曲名>=.auto-cut-work/bgm_ai_1.mp3" \
  --keywords "<本片关键词>" \
  --duration 20 \
  --output .auto-cut-work/风格与字幕预览.html
```

### 5.3 成片人声优化、BGM 人声闪避与通用封装
若原始口播声音偏小或有轻微底噪，可在混音前对人声做温和降噪与响度提升（如 `highpass=f=80,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5:LRA=11`）。启用 BGM 时用 FFmpeg 一步完成人声闪避与通用兼容封装（中间无 BGM 渲染件放 `.auto-cut-work/raw_render.mp4`，仅最终成片输出到当前目录）：
```bash
ffmpeg -y -i .auto-cut-work/raw_render.mp4 -stream_loop -1 -i "<BGM_PATH>" \
  -filter_complex "[1:a]volume=<BGM_VOLUME_DB>dB[bgm];[bgm][0:a]sidechaincompress=threshold=0.03:ratio=3:attack=40:release=280[ducked];[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]" \
  -map 0:v -map "[aout]" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart \
  最终成片-video.mp4
```
