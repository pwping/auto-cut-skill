import React from 'react';
import { OffthreadVideo, staticFile, useVideoConfig } from 'remotion';
import { PiPConfig } from '../types';
import { isPortraitCanvas } from '../utils/timing';

export const SpeakerPiP: React.FC<{
  visible: boolean;
  config: PiPConfig;
  videoSrc?: string;
  borderColor?: string;
  badgeColor?: string;
  shadow?: string;
  topOffsetOverride?: number;
}> = ({
  visible,
  config,
  videoSrc,
  borderColor = 'rgba(255,255,255,0.92)',
  badgeColor = 'rgba(15,23,42,0.76)',
  shadow = '0 18px 44px rgba(15,23,42,0.18)',
  topOffsetOverride,
}) => {
  const { width, height } = useVideoConfig();

  if (!visible || !config.enabled) return null;

  const portrait = isPortraitCanvas(width, height);
  const size = config.size || 220;

  const marginX = portrait ? 48 : 42;
  const marginTop = topOffsetOverride ?? (portrait ? 120 : 42);
  // 竖屏底部避让 22% 平台遮挡区，横屏避让底部字幕区
  const marginBottom = portrait ? Math.round(height * 0.25) : 132;

  const posStyle: React.CSSProperties = {};
  if (config.position === 'top-left') {
    posStyle.top = marginTop;
    posStyle.left = marginX;
  } else if (config.position === 'bottom-left') {
    posStyle.bottom = marginBottom;
    posStyle.left = marginX;
  } else if (config.position === 'bottom-right') {
    posStyle.bottom = marginBottom;
    posStyle.right = portrait ? Math.round(width * 0.16) : marginX;
  } else {
    // 默认 top-right
    posStyle.top = marginTop;
    posStyle.right = marginX;
  }

  const borderRadius =
    config.shape === 'circle' ? '50%' : config.shape === 'rounded' ? 24 : 10;

  const resolvedSrc = videoSrc || staticFile('voiceover.mp4');

  return (
    <div
      style={{
        position: 'absolute',
        ...posStyle,
        width: size,
        height: size,
        overflow: 'hidden',
        zIndex: 50,
        borderRadius,
        border: `2.5px solid ${borderColor}`,
        boxShadow: shadow,
        backgroundColor: '#E2E8F0',
      }}
    >
      <OffthreadVideo
        src={resolvedSrc}
        muted
        style={{
          width: '100%',
          height: '100%',
          objectFit: 'cover',
          objectPosition: config.objectPosition || '50% 35%',
          transform: `scale(${config.zoom ?? 1.12})`,
        }}
      />
      {config.showLiveBadge !== false && config.shape !== 'circle' && (
        <div
          style={{
            position: 'absolute',
            top: 10,
            left: 10,
            backgroundColor: badgeColor,
            color: '#FFFFFF',
            fontSize: 12,
            fontWeight: 800,
            letterSpacing: '0.08em',
            padding: '3px 9px',
            borderRadius: 999,
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            fontFamily:
              '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif',
          }}
        >
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: '50%',
              backgroundColor: '#34D399',
              display: 'inline-block',
            }}
          />
          LIVE
        </div>
      )}
    </div>
  );
};
