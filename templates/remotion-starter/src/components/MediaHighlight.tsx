import React from 'react';

export interface MediaHighlightAnchorProps {
  /** 相对素材缩放容器的百分比坐标 0-100 */
  x: number;
  y: number;
  w: number;
  h: number;
  /** 自动计算防上沿裁切的建议标签方位（y < 14% 时建议 bottom） */
  labelPosition?: 'auto' | 'top' | 'bottom' | 'right';
  /** 由本片视觉风格自由设计的标注外观与动效（通过 children 或 render prop 传入） */
  children?:
    | React.ReactNode
    | ((ctx: { safeLabelPos: 'top' | 'bottom' | 'right' }) => React.ReactNode);
}

/**
 * 纯定位与防裁切标注锚点容器（零预设标注皮肤）：
 * 必须挂载在素材同一个 transform: scale(...) 容器内部，保证推近时不偏移；
 * 具体的圈选/下划线/聚光/箭头/标签等视觉形态 100% 由模型根据本片风格自由原创设计。
 */
export const MediaHighlight: React.FC<MediaHighlightAnchorProps> = ({
  x,
  y,
  w,
  h,
  labelPosition = 'auto',
  children,
}) => {
  const safeLabelPos: 'top' | 'bottom' | 'right' =
    labelPosition === 'auto' ? (y < 14 ? 'bottom' : 'top') : labelPosition;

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
      {typeof children === 'function' ? children({ safeLabelPos }) : children}
    </div>
  );
};
