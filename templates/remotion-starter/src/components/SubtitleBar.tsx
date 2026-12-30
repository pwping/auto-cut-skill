import React, { useMemo } from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { SubtitleItem } from '../types';
import { isPortraitCanvas } from '../utils/timing';

const DEFAULT_FONT_FAMILY =
  '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif';

function escapeRegex(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function stripTrailingPunct(text: string): string {
  return text.replace(/[，。！？；：、,.!?;:…~]+$/g, '').trim();
}

export interface SubtitleBarProps {
  subtitles: SubtitleItem[];
  hide?: boolean;
  /** 是否启用关键词分段高亮（由本片自由设计的字幕方案决定） */
  enableKeywordHighlight?: boolean;
  keywords?: string[];
  /** 由本片自由设计传入的字幕外框/文字样式，不预设任何固定皮肤 */
  boxStyle?: React.CSSProperties;
  /** 由本片自由设计传入的关键词高亮样式 */
  keywordStyle?: React.CSSProperties;
  fontFamily?: string;
  bottomOffsetPx?: number;
  /** 可选完全自定义渲染函数，允许实现任意动效/排版形态的字幕 */
  renderSubtitle?: (ctx: {
    text: string;
    parts: Array<{ text: string; isKeyword: boolean }>;
    frame: number;
    fps: number;
    isPortrait: boolean;
  }) => React.ReactNode;
}

/**
 * 纯技术底座字幕容器（零预设视觉皮肤）：
 * 只负责时间轴精确匹配、行尾标点清理、横竖屏安全区定位、自动换行防溢出与关键词分段，
 * 所有视觉外观与动效完全交由本片风格自由设计传入。
 */
export const SubtitleBar: React.FC<SubtitleBarProps> = ({
  subtitles,
  hide = false,
  enableKeywordHighlight = false,
  keywords = [],
  boxStyle,
  keywordStyle,
  fontFamily = DEFAULT_FONT_FAMILY,
  bottomOffsetPx,
  renderSubtitle,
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
  const resolvedBottom =
    bottomOffsetPx !== undefined
      ? bottomOffsetPx
      : Math.round(height * (portrait ? 0.22 : 0.055));

  const shortSide = Math.min(width, height);
  const baseFontSize = Math.round(shortSide * (portrait ? 0.032 : 0.033));
  const maxSafeFontSize = Math.round(shortSide * (portrait ? 0.037 : 0.04));
  const requestedFontSize = typeof boxStyle?.fontSize === 'number' ? boxStyle.fontSize : baseFontSize;
  const safeFontSize = Math.min(requestedFontSize, maxSafeFontSize);

  const parts = enableKeywordHighlight
    ? cleanText
        .split(kwRegex)
        .map((p, idx) => ({ text: p, isKeyword: idx % 2 === 1 }))
        .filter((item) => item.text.length > 0)
    : [{ text: cleanText, isKeyword: false }];

  const mergedBoxStyle: React.CSSProperties = {
    fontFamily,
    fontWeight: 700,
    lineHeight: 1.28,
    maxWidth: '100%',
    textAlign: 'center',
    wordBreak: 'break-word',
    whiteSpace: 'normal',
    ...boxStyle,
    fontSize: safeFontSize,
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
        padding: portrait ? '0 12% 0 6%' : '0 6%',
        pointerEvents: 'none',
        zIndex: 60,
      }}
    >
      {renderSubtitle ? (
        renderSubtitle({ text: cleanText, parts, frame, fps, isPortrait: portrait })
      ) : (
        <div style={mergedBoxStyle}>
          {parts.map((part, idx) =>
            part.isKeyword ? (
              <span key={idx} style={keywordStyle}>
                {part.text}
              </span>
            ) : (
              <span key={idx}>{part.text}</span>
            )
          )}
        </div>
      )}
    </div>
  );
};
