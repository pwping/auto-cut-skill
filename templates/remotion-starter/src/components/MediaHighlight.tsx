import React from 'react';

/**
 * 确定性几何换算纯函数：给定原素材显示分辨率与外框像素尺寸，计算内层舞台精确像素尺寸。
 * 无论横屏/竖屏/超宽/超窄窗口，也不管 contain 还是 cover，都保证 0 变形、0 黑边坐标偏差。
 */
export function computeMediaStageRect(
  mediaWidth: number,
  mediaHeight: number,
  containerWidth: number,
  containerHeight: number,
  fit: 'contain' | 'cover' = 'contain'
): { width: number; height: number } {
  const safeW = Math.max(1, mediaWidth);
  const safeH = Math.max(1, mediaHeight);
  const scale =
    fit === 'cover'
      ? Math.max(containerWidth / safeW, containerHeight / safeH)
      : Math.min(containerWidth / safeW, containerHeight / safeH);
  return {
    width: Math.round(safeW * scale * 100) / 100,
    height: Math.round(safeH * scale * 100) / 100,
  };
}

export interface MediaStageProps {
  /** 原始图片或视频的真实显示像素宽度（由 ffprobe / locate_frames.py 返回，已自动处理旋转元数据） */
  mediaWidth: number;
  /** 原始图片或视频的真实显示像素高度（由 ffprobe / locate_frames.py 返回，已自动处理旋转元数据） */
  mediaHeight: number;
  /** 强烈建议传入外层展示窗口的精确像素宽/高（确保任意极端宽高比和 contain/cover 模式恒为 0 像素偏差） */
  containerWidth?: number;
  containerHeight?: number;
  /** 适配模式：默认 contain（完整显示素材无裁切）；cover 时超界部分由外框裁切，但内层坐标系仍 100% 对齐原素材 */
  fit?: 'contain' | 'cover';
  /** 可选：镜头推近倍数（默认 1）与焦点百分比（0-100），施加在舞台容器上保证素材与所有锚点同步缩放 */
  zoom?: number;
  focusX?: number;
  focusY?: number;
  /** 可选：外层窗口附加样式（圆角、边框、阴影等） */
  style?: React.CSSProperties;
  /** 内部放 <OffthreadVideo>/<Img>（width:100%, height:100%, objectFit:'fill'）以及 <MediaAnchor>/<MediaHighlight> */
  children: React.ReactNode;
}

/**
 * 纯几何坐标对齐舞台容器（零预设动效、零皮肤）：
 * 彻底解决 <OffthreadVideo objectFit="contain"|"cover"> 产生黑边或裁切导致百分比坐标漂移的根因。
 *
 * 原理：
 * 1. 内层舞台盒严格锁定为原始素材真实显示宽高比 (mediaWidth / mediaHeight)，内部视频/图片用 objectFit: 'fill' 铺满（0 变形、0 黑边）。
 * 2. 所有 <MediaAnchor x y> / <MediaHighlight x y w h> 作为该舞台盒的绝对定位子元素，与素材共享同一个坐标系和同一个 transform 缩放。
 * 3. 因此在 locate_frames.py 原图上读出的 (x%, y%) 与最终渲染落点误差恒为 0 像素。
 */
export const MediaStage: React.FC<MediaStageProps> = ({
  mediaWidth,
  mediaHeight,
  containerWidth,
  containerHeight,
  fit = 'contain',
  zoom = 1,
  focusX = 50,
  focusY = 50,
  style,
  children,
}) => {
  const safeW = Math.max(1, mediaWidth);
  const safeH = Math.max(1, mediaHeight);

  let stageStyle: React.CSSProperties;
  if (containerWidth && containerHeight && containerWidth > 0 && containerHeight > 0) {
    const rect = computeMediaStageRect(safeW, safeH, containerWidth, containerHeight, fit);
    stageStyle = {
      position: 'relative',
      width: rect.width,
      height: rect.height,
      flexShrink: 0,
    };
  } else {
    // 兜底：未传容器精确像素时保持原始比例且不超出父容器（强烈建议始终传入 containerWidth / containerHeight）
    stageStyle = {
      position: 'relative',
      aspectRatio: `${safeW} / ${safeH}`,
      width: safeW >= safeH ? '100%' : 'auto',
      height: safeW >= safeH ? 'auto' : '100%',
      maxWidth: '100%',
      maxHeight: '100%',
      flexShrink: 0,
    };
  }

  if (zoom !== 1) {
    stageStyle.transformOrigin = `${focusX}% ${focusY}%`;
    stageStyle.transform = `scale(${zoom})`;
  }

  return (
    <div
      style={{
        position: 'relative',
        boxSizing: 'border-box',
        width: containerWidth ?? '100%',
        height: containerHeight ?? '100%',
        overflow: 'hidden',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        ...style,
      }}
    >
      <div style={stageStyle}>{children}</div>
    </div>
  );
};

export interface MediaAnchorProps {
  /** 相对原素材真实画面的精确目标点百分比坐标 0-100 */
  x: number;
  y: number;
  /** 可选 zIndex（默认 30） */
  zIndex?: number;
  /**
   * 任意自由创作的视觉引导内容。
   * 注意：MediaAnchor 是 0×0 纯数学零尺寸原点，内部 (0, 0) 精确对应原素材的 (x%, y%)。
   * 中心图形请用 position:'absolute', left:0, top:0, transform:'translate(-50%,-50%)' 钉在原点，
   * 旁挂文字/说明请用 position:'absolute' 从原点向外偏移，绝不会因为文字长度把目标落点拉偏！
   */
  children?: React.ReactNode;
}

/**
 * 纯 0×0 零尺寸点位原点容器（零形态暗示、零预设动效、零拉偏）：
 * 必须放置在 <MediaStage> 内部；容器自身宽高恒为 0，(0, 0) 严格锚定原素材 (x%, y%)，
 * 彻底杜绝传统 translate(-50%, -50%) 包裹“图形 + 旁挂文字”时被文字宽度拉偏落点的 Bug。
 */
export const MediaAnchor: React.FC<MediaAnchorProps> = ({
  x,
  y,
  zIndex = 30,
  children,
}) => {
  return (
    <div
      style={{
        position: 'absolute',
        left: `${x}%`,
        top: `${y}%`,
        width: 0,
        height: 0,
        overflow: 'visible',
        pointerEvents: 'none',
        zIndex,
      }}
    >
      {children}
    </div>
  );
};

export interface MediaHighlightAnchorProps {
  /** 相对原素材真实画面的目标区域百分比坐标 0-100（左上角 x, y 与宽高 w, h） */
  x: number;
  y: number;
  w: number;
  h: number;
  /** 可选 zIndex（默认 25） */
  zIndex?: number;
  /** 由大模型根据当前文案与风格自由用 Remotion (SVG / CSS / spring / Easing) 动态创作的标注内容 */
  children?: React.ReactNode;
}

/**
 * 纯区域坐标锚点容器（零形态暗示、零预设皮肤）：
 * 必须挂载在 <MediaStage> 内部，保证推近或不同容器比例时 0 像素偏移；
 * 不预设任何框体或标签方位，具体动态视觉引导形态 100% 由模型自由创作。
 */
export const MediaHighlight: React.FC<MediaHighlightAnchorProps> = ({
  x,
  y,
  w,
  h,
  zIndex = 25,
  children,
}) => {
  return (
    <div
      style={{
        position: 'absolute',
        left: `${x}%`,
        top: `${y}%`,
        width: `${w}%`,
        height: `${h}%`,
        pointerEvents: 'none',
        zIndex,
      }}
    >
      {children}
    </div>
  );
};
