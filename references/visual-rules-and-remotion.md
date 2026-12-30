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
| 字幕审美红线 | 字号 `34～38px`（1080p），优先单行 | 字号 **`32～36px`**（1080 宽），尽量单行（竖屏提取字幕建议 `--max-chars 12`） | 轻盈精致：优先描边投影纯字或轻薄微底（`padding: 8px 18px`，`borderRadius: 10～14px`），**严禁把两行大字塞进 `999px` 巨型厚重黑药丸/黑砖块** |
| 中文字体栈 | `"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif` | 同左 | 同左 |

---

## 2. Remotion 工程底座复用

在 `.remotion-work/` 初始化工程时，直接复制并复用 `templates/remotion-starter/`：
- `src/Root.tsx`：用 `calculateMetadata` 动态读取画幅、帧率与总帧数。
- `src/utils/timing.ts`：用 `secToFrameRange(startSec, endSec, fps)` 无缝计算 `<Sequence>` 的 `from` 与 `durationInFrames`，消灭 1 帧闪烁或重叠。
- `src/components/SubtitleBar.tsx`：同步字幕、自动换行与关键词高亮（样式由本片设计传入，与预览页 1:1 一致）。
- `src/components/SpeakerPiP.tsx` / `src/components/MediaHighlight.tsx`：按需复用或直接自由定制。

---

## 3. 四大核心动态场景写法（拒绝静态 PPT）

### 3.1 视频素材真实播放 + 精准时间对齐 + 局部推近
用户提供了操作录屏或视频素材时，**严禁截成静图**！必须用 `<OffthreadVideo>` 真实播放，并用独立 `<Sequence>` 包裹以确保 `startFrom` 帧号准确：

```tsx
import { OffthreadVideo, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';

export const ActiveVideoClip: React.FC<{
  src: string;
  startFromSec?: number;
  playbackRate?: number;
  focusX?: number; // 0-100 推近焦点百分比
  focusY?: number;
  zoom?: number;   // 例如 1.0 -> 1.45 平滑推近
  muted?: boolean;
}> = ({ src, startFromSec = 0, playbackRate = 1, focusX = 50, focusY = 50, zoom = 1.0, muted = true }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame, fps, config: { damping: 18, stiffness: 120 } });
  const scale = zoom > 1 ? interpolate(p, [0, 1], [1.0, zoom]) : 1;

  return (
    <div style={{ width: '100%', height: '100%', overflow: 'hidden', position: 'relative' }}>
      <OffthreadVideo
        src={src}
        startFrom={Math.round(startFromSec * fps)}
        playbackRate={playbackRate}
        muted={muted}
        style={{
          width: '100%',
          height: '100%',
          objectFit: 'contain',
          transformOrigin: `${focusX}% ${focusY}%`,
          transform: `scale(${scale})`,
        }}
      />
    </div>
  );
};
```

### 3.2 操作点击动效（光标滑入 + 点击波纹 + 精准卡口播）
遇到操作录屏，在口播说到某个点击动作的精确词级时刻（读 `口播字幕词级.json`），在**与视频同一个缩放容器内**叠加点击动效（光标 + 扩散波纹 + 轻高亮圈），让观众一眼看清点在哪里：
- 坐标定位：用 `python scripts/locate_frames.py --input <视频> --times <秒数>` 抽关键帧，再用 `read_file` 亲眼读出点击目标的百分比坐标 `{x, y}`。
- 动效组合：点击前 0.3s 光标滑入目标 → 点击瞬间触发圆环波纹扩散（`scale: 0.4 -> 1.8, opacity: 1 -> 0`）+ 短促高亮提示 + 同步 `click` 音效 → 页面切换时标注同步消失，零残留。

### 3.3 人物头像平滑动态编排（单路视频源）
- 全片**只挂载唯一一路口播人物视频源**，严禁叠第二路造成重影、闪帧或双音轨。
- 推荐自然动线（用户有明确指令则按用户指令执行）：
  - **开场破冰（前 3～5 秒）**：大画面或较大圆角/圆形窗口居中或偏上展示，快速建立亲和力；
  - **进入干货/操作演示后**：平滑 `spring` 缩放并移动到边角（避开手机屏幕核心操作区与底部字幕区）；
  - **全片克制移动 3～4 次**：仅在大章节切换、重点总结或画面重心明显变化时平滑移位或短暂切大，不频繁乱跳。

### 3.4 节奏与补缺原则
- **3 秒节奏感**：单画面停留尽量 ≤ 3 秒；若某段口播持续讲同一界面 5～8 秒，通过“镜头推近 → 点击波纹 → 切到下一个焦点 / 弹出关键词胶囊”保持视觉流动。
- **真实官方图标与无版权素材**：提到软件/平台尽量提取本机或官方真实图标（存 `assets/icons/`）；缺素材段落优先做高审美动态信息图/花字，或从 Pexels / Pixabay / Unsplash 选取色调统一的无水印高清素材（存 `assets/stock/`）。
- **隐私脱敏**：若录屏中有真实邮箱、手机号、价格、住址等敏感信息，在视频同一缩放容器内贴稳静止模糊/色块遮罩。

---

## 4. 参考视频与动效库复用（有参考才执行）

- **标准 `motion-preset*` 复刻**：原目录只读。先 `read_file` 看 `preview-frames/`，拷贝 `components/` 至 `.remotion-work/src/preset/` 直接复用组件并替换新文案与素材，预览页传 `--motion-preset <目录>`。
- **参考视频逆向复刻**（绝不挪用原片画面）：
  1. `python scripts/analyze_ref_video.py keyframes --input <参考视频> --out-dir .ref-frames --max-frames 12`
  2. `python scripts/analyze_ref_video.py strip --input <参考视频> --times <典型秒数> --window 0.9 --out-dir .ref-frames`
  3. 用 `read_file` 观察配色 HEX、字体层级、切镜节奏与缓动曲线，在 Remotion 中复刻出 20 秒样片，再用 `analyze_ref_video.py compare` 左右对照微调。

---

## 5. 20 秒预览页、实时 SFX 与音频混音

### 5.1 实时动作音效（`Shouzhuo-SFX`）
根据 Remotion 动画时间点写 `sfx_actions.json`（详见 [sfx-guide.md](./sfx-guide.md)），合成并挂载在顶层（音量 `0.30～0.42`，不盖人声）：
```bash
python scripts/sfx/render_sfx.py sfx_actions.json --out .remotion-work/public/sfx_mix.wav
```

### 5.2 生成 20 秒精做样片与交互式预览页
只渲染 **1 套最合适的 20 秒样片**（`hideSubtitle: true`），搭配 **3 款差异化候选字幕**（`preview_subtitles.json`）与 **定制/内置 BGM**：
```bash
# 以 30fps 为例，20 秒为 0-599 帧（60fps 为 0-1199）
npx remotion render src/index.ts MainVideo preview-style-1.mp4 --frames=0-599 --props=props-preview.json --codec=h264 --pixel-format=yuv420p

# 可选：现场合成 1 首贴合本片的定制卡点 BGM（详见 references/bgm-guide.md）
python scripts/generate_bgm.py bgm_score_1.json --out bgm_ai_1.mp3

# 生成 20 秒审片页（单套样片 + 3 款字幕实时切换 + BGM 试听与音量调节）
python scripts/build_preview_html.py \
  --styles-json preview_styles.json \
  --subtitle-styles-json preview_subtitles.json \
  --srt 口播字幕文件.srt \
  --topic "<解说方向>" \
  --aspect 9:16 \
  --ai-bgm "<定制曲名>=bgm_ai_1.mp3" \
  --keywords "<本片关键词>" \
  --duration 20 \
  --output 风格与字幕预览.html
```

### 5.3 成片人声优化、BGM 人声闪避与通用封装
若原始口播声音偏小或有轻微底噪，可在混音前对人声做温和降噪与响度提升（如 `highpass=f=80,afftdn=nf=-25,loudnorm=I=-16:TP=-1.5:LRA=11`）。启用 BGM 时用 FFmpeg 一步完成人声闪避与通用兼容封装：
```bash
ffmpeg -y -i raw_render.mp4 -stream_loop -1 -i "<BGM_PATH>" \
  -filter_complex "[1:a]volume=<BGM_VOLUME_DB>dB[bgm];[bgm][0:a]sidechaincompress=threshold=0.02:ratio=6:attack=50:release=300[ducked];[0:a][ducked]amix=inputs=2:duration=first:dropout_transition=2[aout]" \
  -map 0:v -map "[aout]" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -movflags +faststart \
  最终成片-video.mp4
```
