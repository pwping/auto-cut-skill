# 实时动态动作音效指南（Shouzhuo-SFX 融合引擎）

本指南基于开源 **Shouzhuo-SFX** 引擎（MIT 许可证，已内置于 `scripts/sfx/`，纯 Python 标准库零额外依赖）。
它不是死板贴现成录音，而是让 Agent **直接阅读本片的 Remotion 动画源码与时间轴，提取动作、时长、方向与缓动曲线（`cubic-bezier` / `spring` / `velocity_curve`），实时合成波峰精准对齐的立体声 SFX 音轨（WAV）**。

---

## 1. 核心配音美学：主力基底层 vs 高频中和层

4 个合成引擎**不是平级四选一**，而是按频段与听感职能分为两层，确保整片声音质感厚实高级、绝不刺耳：

- **主力基底层（偏暗、偏厚、有实体感，承担全片约 70%–85% 动作）**：
  - **`whoosh`**：切镜转场（`match_cut`）、镜头推近、卡片滑入/划出（`swipe` / `whoosh` / `reverse_in`）与空气动量；
  - **`click`**（`click` / `soft_click` / `press` / `release` / `double_click`）：一切干脆的物理触发、卡片弹出、元素落位、图标出现与轻碰（**不限于鼠标点击**）；
  - **`type`**（`typing` / `key` / `enter` / `backspace`）：逐字打字机标题、代码输入、回车与退格节奏。
- **高频中和层（偏高音、清脆颗粒感，克制点睛，切忌堆砌）**：
  - **`select`**（`select` / `hover` / `toggle_on` / `toggle_off` / `drag_select`）：用于中和基底层的低频厚重感，只在**真正的状态确认、标注框焦点锁定、开关切换或高潮定格帧**少量提亮；
  - 常规口播视频中，`select` 占比控制在总动作的 **≤ 25%–30%**，避免连续 `>= 3` 个主动作都用 `select`。

---

## 2. 动作类型与关键参数总表

| 画面动画事件 | `action` | 引擎 | 对齐与关键参数 |
| :--- | :--- | :--- | :--- |
| 卡片弹出、元素落位、图标出现、点击 | `click`、`soft_click`、`press`、`release`、`double_click` | `click`（主力基底） | 对齐出现/落点 `at_sec`；支持 `pan`（`-1..1`）；`soft_click` 适合密集节奏后半段或辅助落位 |
| 逐字打字、代码/终端输入 | `typing`、`key`、`enter`、`backspace` | `type`（主力基底） | `typing` 填 `text`，优先传每字精确秒数 `key_times_sec`（`\b` 退格、`\n` 回车），或传 `at_sec` + `duration_sec` |
| 切镜转场、滑入滑出、推近聚焦、吸入 | `match_cut`、`whoosh`、`swipe`、`reverse_in` | `whoosh`（主力基底） | `match_cut` 的 `at_sec`/`peak_at_sec` 就是切镜帧，引擎自动提前起势让波峰正撞切点；支持 `duration_sec`（`0.10–6.0s`）、`easing` / `cubic-bezier(...)`、`velocity_curve`、`direction`（`ltr`/`rtl`）或 `pan_from`/`pan_to` |
| 焦点锁定、标注定格、状态确认、开关 | `select`、`hover`、`toggle_on`、`toggle_off` | `select`（高频中和） | `select` 确认峰在起点后约 `135ms`：填 `peak_at_sec` 可把脆响精准锁在定格/高亮锁定帧 |
| 框选、连续拖拽扫过、进度条/列表扫描 | `drag_select` | `select`（高频中和） | 仅用于真实框选/拖扫/连续滚动；支持 `duration_sec`、`easing`、`direction`；纯滚动无末尾锁止音可加 `"profile": { "drag_lock": 0 }` |

---

## 3. 缓动曲线、波峰对齐与立体声像

- **`easing`**：支持 `linear`、`ease`、`ease-in`、`ease-out`、`ease-in-out`、`sine-in-out`、`cubic-in-out`、`quart-in-out`、`expo-out`、`expo-in-out`、`spring`，以及任意 **`cubic-bezier(x1, y1, x2, y2)`**（直接复用本片 Remotion 动画使用的曲线！）。
- **`peak_at_sec`（波峰对齐）**：
  - 切镜转场用 `match_cut`（把 `at_sec` 设为切镜秒数，波峰自动对准切镜帧）；
  - 推近/滑入同时给 `at_sec` 与 `peak_at_sec`，引擎自动重塑曲线实现起点与最快帧双锁定；
  - 画面标注框定格用 `select` + `peak_at_sec`，让清脆确认声精准卡在框体锁定瞬间。
- **立体声像（`direction` / `pan`）**：
  - 元素从左往右划入填 `"direction": "ltr"`，从右往左填 `"rtl"`；
  - 离散弹卡可按画面 X 坐标轻微摆位（建议 `-0.45` 到 `+0.45`，既立体又不偏耳）。
- **音色微调（`profile`，范围 `0..100`）**：可在顶层按引擎统一调音色风格（例如更清脆科技感或更温润厚重），也可单条动作覆盖：
  - `whoosh`: `tone`, `weight`, `short_punch`, `mid_depth`, `long_swell`, `rev_pull`
  - `click`: `crisp`, `hardness`, `soft_level`, `dbl_speed`
  - `select`: `tone`, `body`, `select_snap`, `drag_lock`
  - `type`: `type_crisp`, `type_hardness`, `bs_pitch`

---

## 4. 在 Auto Cut 工作流中的使用命令

### 4.1 编写 `sfx_actions.json`（由 Agent 读取本片 Remotion 动画代码精确生成）
```json
{
  "duration_sec": 15.0,
  "sample_rate": 48000,
  "profile": {
    "whoosh": { "tone": 48, "weight": 60 },
    "click": { "crisp": 58, "hardness": 52 },
    "select": { "tone": 52, "select_snap": 55 }
  },
  "actions": [
    { "action": "click", "at_sec": 0.08, "pan": -0.2, "gain": 0.85, "note": "开场主标题落位" },
    { "action": "soft_click", "at_sec": 0.35, "pan": 0.25, "gain": 0.72, "note": "副卡片弹入" },
    { "action": "match_cut", "at_sec": 4.14, "duration_sec": 0.36, "easing": "cubic-bezier(0.22, 1, 0.36, 1)", "direction": "ltr", "gain": 0.9, "note": "切入实证截图" },
    { "action": "select", "peak_at_sec": 4.35, "pan": 0.0, "gain": 0.78, "note": "画面标注框 1 锁定" },
    { "action": "typing", "at_sec": 5.20, "duration_sec": 0.85, "text": "AI Pro", "gain": 0.65, "note": "标签打字出现" }
  ]
}
```

### 4.2 实时合成立体声 SFX 音轨
```bash
# 第 3 步（前 20 秒预览样片）：将 duration_sec 设为 20.0 合成 20 秒 SFX 轨
python scripts/sfx/render_sfx.py .auto-cut-work/sfx_actions_preview.json --out .auto-cut-work/remotion/public/sfx_mix.wav

# 第 4 步（正式全片）：按全片真实时长合成完整 SFX 轨
python scripts/sfx/render_sfx.py .auto-cut-work/sfx_actions_full.json --out .auto-cut-work/remotion/public/sfx_mix.wav
```

### 4.3 在 Remotion 中一键挂载（与口播人声自然平衡）
在 `MainVideo.tsx` 顶层挂载一条 `<Audio>` 即可，音量控制在清晰克制的 **`0.30`～`0.42`（约 `-12dB`～`-16dB`）**，确保节奏爽感清晰且绝不盖过 `-17 LUFS` 口播人声：
```tsx
<Audio src={staticFile('sfx_mix.wav')} volume={0.36} />
```
> 若用户明确说“不要音效”，则不生成、不挂载 `sfx_mix.wav`；若用户提供了参考视频自定义音效包或特殊氛围需求，也可自由叠加外部音效。
