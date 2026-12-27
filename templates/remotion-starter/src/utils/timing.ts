/**
 * 精确时间轴换算工具：
 * 使用 Math.round(endSec * fps) - Math.round(startSec * fps) 计算每个 Sequence 的起止帧，
 * 确保相邻场景无缝衔接，彻底消除因浮点四舍五入导致的 1 帧黑屏闪烁或 1 帧重叠。
 */
export function secToFrame(sec: number, fps: number): number {
  return Math.max(0, Math.round(sec * fps));
}

export function secToFrameRange(
  startSec: number,
  endSec: number,
  fps: number,
  maxTotalFrames?: number
): { from: number; durationInFrames: number } {
  const from = secToFrame(startSec, fps);
  const rawEnd = secToFrame(endSec, fps);
  const clampedEnd = maxTotalFrames !== undefined ? Math.min(rawEnd, maxTotalFrames) : rawEnd;
  const durationInFrames = Math.max(1, clampedEnd - from);
  return { from, durationInFrames };
}

/**
 * 判断当前是否处于竖屏布局（高明显大于宽）
 */
export function isPortraitCanvas(width: number, height: number): boolean {
  return height > width * 1.15;
}

/**
 * 获取画布安全区内边距（自动适配 16:9 横屏、9:16 竖屏及 1:1 / 3:4 等任意画幅）
 */
export function getSafeAreaPadding(
  width: number,
  height: number,
  pip?: { enabled: boolean; position: string; size: number }
): { top: number; right: number; bottom: number; left: number } {
  const portrait = isPortraitCanvas(width, height);
  const baseX = Math.round(width * 0.032);
  const baseTop = portrait ? Math.round(height * 0.06) : Math.round(height * 0.055);
  // 竖屏严格避开底部 20% 与右侧 15% 平台遮挡区
  const baseBottom = portrait ? Math.round(height * 0.25) : Math.round(height * 0.13);
  const baseRight = portrait ? Math.round(width * 0.16) : baseX;

  let top = baseTop;
  let right = baseRight;
  let bottom = baseBottom;
  let left = baseX;

  if (pip && pip.enabled && !portrait) {
    const reserve = pip.size + 72;
    if (pip.position === 'top-right' || pip.position === 'bottom-right') {
      right = Math.max(right, reserve);
    } else if (pip.position === 'top-left' || pip.position === 'bottom-left') {
      left = Math.max(left, reserve);
    }
  }
  return { top, right, bottom, left };
}
