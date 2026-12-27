import React, { useMemo } from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { SubtitleItem, SubtitleStyleId } from '../types';
import { isPortraitCanvas } from '../utils/timing';

const DEFAULT_FONT_FAMILY =
  '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif';

function escapeRegex(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function stripTrailingPunct(text: string): string {
  return text.replace(/[，。！？；：、,.!?;:…~]+$/g, '').trim();
}

export const SubtitleBar: React.FC<{
  subtitles: SubtitleItem[];
  styleId: SubtitleStyleId;
  hide?: boolean;
  keywords?: string[];
  accentColor?: string;
  fontFamily?: string;
  bottomOffsetPx?: number;
}> = ({
  subtitles,
  styleId,
  hide = false,
  keywords = [],
  accentColor = '#2563EB',
  fontFamily = DEFAULT_FONT_FAMILY,
  bottomOffsetPx,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();

  const kwRegex = useMemo(() => {
    const customParts = keywords
      .filter((k) => typeof k === 'string' && k.trim().length > 0)
      .sort((a, b) => b.length - a.length)
      .map(escapeRegex);
    const genericPatterns = [
      '[A-Za-z][A-Za-z0-9.+_-]{1,24}(?:\\s+[A-Za-z0-9.+_-]{1,16}){0,2}',
      '(?:US\\$|\\$|¥|€)?\\d+(?:\\.\\d+)?\\s*(?:%|倍|折|万|亿|元|块|刀|美元|天|年|个月|小时|分钟|秒|fps|FPS|TB|GB|MB|KB|K)?',
    ];
    return new RegExp(`(${[...customParts, ...genericPatterns].join('|')})`, 'g');
  }, [keywords]);

  if (hide) return null;

  const sec = frame / fps;
  const active = subtitles.find((s) => sec >= s.start && sec < s.end);
  if (!active) return null;

  const cleanText = stripTrailingPunct(active.text);
  const portrait = isPortraitCanvas(width, height);

  // 与 build_preview_html.py 对齐：横屏默认底部 5.5%（1080p 约 60px），竖屏避开底部 20% 遮挡区（22%，1920p 约 422px）
  const resolvedBottom =
    bottomOffsetPx !== undefined
      ? bottomOffsetPx
      : Math.round(height * (portrait ? 0.22 : 0.055));

  // 字号按画布短边自适应，并允许长句自动换行，绝不因 nowrap 冲出画面裁切
  const shortSide = Math.min(width, height);
  const baseFontSize = Math.round(shortSide * (portrait ? 0.041 : 0.036));

  let boxStyle: React.CSSProperties = {
    fontFamily,
    fontSize: baseFontSize,
    fontWeight: 800,
    letterSpacing: '0.02em',
    lineHeight: 1.32,
    maxWidth: portrait ? '82%' : '86%',
    textAlign: 'center',
    wordBreak: 'break-word',
    whiteSpace: 'normal',
  };

  if (styleId === 'capsule-dark') {
    boxStyle = {
      ...boxStyle,
      backgroundColor: 'rgba(17, 24, 39, 0.94)',
      color: '#FFFFFF',
      padding: `${Math.round(baseFontSize * 0.28)}px ${Math.round(baseFontSize * 0.78)}px`,
      borderRadius: 999,
      boxShadow: '0 10px 28px rgba(0,0,0,0.28)',
    };
  } else if (styleId === 'keyword-highlight') {
    boxStyle = {
      ...boxStyle,
      backgroundColor: 'rgba(17, 24, 39, 0.94)',
      color: '#FFFFFF',
      padding: `${Math.round(baseFontSize * 0.28)}px ${Math.round(baseFontSize * 0.78)}px`,
      borderRadius: 16,
      border: '1.5px solid rgba(250, 204, 21, 0.38)',
      boxShadow: '0 10px 30px rgba(0,0,0,0.3)',
    };
  } else if (styleId === 'clean-outline') {
    boxStyle = {
      ...boxStyle,
      backgroundColor: 'transparent',
      color: '#FFFFFF',
      fontSize: Math.round(baseFontSize * 1.15),
      fontWeight: 900,
      WebkitTextStroke: '2px #111827',
      paintOrder: 'stroke fill',
      textShadow: '0 3px 0 #111827, 0 6px 18px rgba(0,0,0,0.55)',
      padding: '6px 18px',
    };
  } else if (styleId === 'editorial-bar') {
    boxStyle = {
      ...boxStyle,
      backgroundColor: 'rgba(250, 247, 240, 0.95)',
      color: '#111827',
      padding: `${Math.round(baseFontSize * 0.28)}px ${Math.round(baseFontSize * 0.72)}px`,
      borderRadius: 12,
      borderLeft: `7px solid ${accentColor}`,
      boxShadow: '0 10px 28px rgba(15,23,42,0.18)',
      backdropFilter: 'blur(10px)',
    };
  }

  const renderContent = () => {
    if (styleId !== 'keyword-highlight') {
      return cleanText;
    }
    const parts = cleanText.split(kwRegex);
    return parts.map((part, idx) => {
      if (!part) return null;
      const isMatch = idx % 2 === 1;
      if (isMatch) {
        return (
          <span
            key={idx}
            style={{
              color: '#FACC15',
              fontWeight: 900,
              fontSize: '1.12em',
              padding: '0 2px',
            }}
          >
            {part}
          </span>
        );
      }
      return <span key={idx}>{part}</span>;
    });
  };

  return (
    <div
      style={{
        position: 'absolute',
        left: 0,
        right: 0,
        bottom: resolvedBottom,
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        padding: portrait ? '0 16% 0 6%' : '0 5%',
        pointerEvents: 'none',
        zIndex: 60,
      }}
    >
      <div style={boxStyle}>{renderContent()}</div>
    </div>
  );
};
