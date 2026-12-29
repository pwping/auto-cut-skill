import React from 'react';

export interface MediaHighlightAnchorProps {
  /** 相对素材缩放容器的目标区域百分比坐标 0-100 */
  x: number;
  y: number;
  w: number;
  h: number;
  /** 由大模型根据当前文案与风格自由用 Remotion (SVG / CSS / spring / Easing) 动态创作的标注内容 */
  children?: React.ReactNode;
}

/**
 * 纯坐标锚点容器（零形态暗示、零预设皮肤）：
 * 必须挂载在素材同一个 transform: scale(...) 容器内部，保证推近时不偏移；
 * 不预设任何框体或标签方位，具体动态视觉引导形态 100% 由模型自由创作。
 */
export const MediaHighlight: React.FC<MediaHighlightAnchorProps> = ({
  x,
  y,
  w,
  h,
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
        zIndex: 25,
      }}
    >
      {children}
    </div>
  );
};
