import React from 'react';
import { spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { DefaultHighlightStyle } from '../types';

export const MediaHighlight: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  styleType?: DefaultHighlightStyle | string;
  color?: string;
  label?: string;
  labelPosition?: 'auto' | 'top' | 'bottom' | 'right';
}> = ({
  x,
  y,
  w,
  h,
  styleType = 'tab-glow-box',
  color,
  label,
  labelPosition = 'auto',
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame, fps, config: { damping: 16, stiffness: 175 } });
  const pulse = 1 + Math.sin(frame * 0.22) * 0.012;

  const resolvedColor =
    color ||
    (styleType === 'popout-spotlight'
      ? '#34D399'
      : styleType === 'neon-glow-frame'
      ? '#3B82F6'
      : '#FACC15');

  // 上沿防裁切：当框体顶部靠近画框边缘 (y < 14%) 时自动切换为 bottom
  const resolvedPos: 'top' | 'bottom' | 'right' =
    labelPosition === 'auto' ? (y < 14 ? 'bottom' : 'top') : labelPosition;

  let labelStyle: React.CSSProperties = {
    position: 'absolute',
    backgroundColor: resolvedColor,
    color: '#111827',
    fontSize: 16,
    fontWeight: 900,
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif',
    padding: '4px 12px',
    whiteSpace: 'nowrap',
    boxShadow: '0 4px 14px rgba(0,0,0,0.22)',
    transform: `scale(${p})`,
    zIndex: 30,
  };

  if (resolvedPos === 'bottom') {
    labelStyle = {
      ...labelStyle,
      top: '100%',
      marginTop: 4,
      left: -2,
      borderRadius: '0px 8px 8px 8px',
      transformOrigin: 'left top',
    };
  } else if (resolvedPos === 'right') {
    labelStyle = {
      ...labelStyle,
      left: '100%',
      marginLeft: 8,
      top: '50%',
      transform: `translateY(-50%) scale(${p})`,
      borderRadius: 8,
      transformOrigin: 'left center',
    };
  } else {
    labelStyle = {
      ...labelStyle,
      bottom: '100%',
      marginBottom: 4,
      left: -2,
      borderRadius: '8px 8px 8px 0px',
      transformOrigin: 'left bottom',
    };
  }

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
      {styleType === 'popout-spotlight' && (
        <div
          style={{
            width: '100%',
            height: '100%',
            borderRadius: 12,
            border: `3px solid ${resolvedColor}`,
            boxShadow: `0 0 20px ${resolvedColor}88, 0 0 0 9999px rgba(17, 24, 39, 0.34)`,
            transform: `scale(${(0.96 + p * 0.04) * pulse})`,
            opacity: p,
            position: 'relative',
            boxSizing: 'border-box',
          }}
        >
          {label && <div style={labelStyle}>{label}</div>}
        </div>
      )}

      {styleType === 'neon-glow-frame' && (
        <div
          style={{
            width: '100%',
            height: '100%',
            borderRadius: 12,
            border: `3.5px solid ${resolvedColor}`,
            boxShadow: `0 0 22px ${resolvedColor}99, inset 0 0 12px ${resolvedColor}33`,
            transform: `scale(${(0.94 + p * 0.06) * pulse})`,
            opacity: p,
            position: 'relative',
            boxSizing: 'border-box',
          }}
        >
          {label && <div style={labelStyle}>{label}</div>}
        </div>
      )}

      {styleType !== 'popout-spotlight' && styleType !== 'neon-glow-frame' && (
        <div
          style={{
            width: '100%',
            height: '100%',
            borderRadius: 10,
            border: `3px solid ${resolvedColor}`,
            backgroundColor: `${resolvedColor}20`,
            boxShadow: `0 0 22px ${resolvedColor}77, inset 0 0 10px ${resolvedColor}33`,
            transform: `scale(${(0.95 + p * 0.05) * pulse})`,
            opacity: p,
            position: 'relative',
            boxSizing: 'border-box',
          }}
        >
          {label && <div style={labelStyle}>{label}</div>}
        </div>
      )}
    </div>
  );
};
