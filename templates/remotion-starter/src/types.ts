export type SubtitleStyleId =
  | 'capsule-dark'
  | 'keyword-highlight'
  | 'clean-outline'
  | 'editorial-bar'
  | (string & {});

export type DefaultHighlightStyle =
  | 'popout-spotlight'
  | 'neon-glow-frame'
  | 'tab-glow-box';

export type PiPPosition = 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left';
export type PiPShape = 'square' | 'rounded' | 'circle';

export interface SubtitleItem {
  start: number;
  end: number;
  text: string;
}

export interface PiPConfig {
  hasSpeaker?: boolean;
  enabled: boolean;
  position: PiPPosition;
  shape: PiPShape;
  size: number;
  objectPosition?: string;
  zoom?: number;
  showLiveBadge?: boolean;
}

export interface HighlightItem {
  startSec: number;
  endSec: number;
  style: DefaultHighlightStyle | string;
  color?: string;
  label?: string;
  labelPosition?: 'auto' | 'top' | 'bottom' | 'right';
  box: { x: number; y: number; w: number; h: number };
}

export interface SceneItem {
  id: string;
  chapter?: string;
  startSec: number;
  endSec: number;
  subtitleText?: string;
  visualType?: string;
  layout?: string;
  mediaPath?: string;
  highlightRequired?: boolean;
  zoom?: { enabled: boolean; focusX: number; focusY: number; scale: number };
  highlights?: HighlightItem[];
  showPip?: boolean;
}

export interface StoryboardData {
  aspectRatio: string;
  width: number;
  height: number;
  fps: number;
  durationSec?: number;
  voiceoverVideo: string;
  subtitleSrt?: string;
  highlightKeywords?: string[];
  pip: PiPConfig;
  scenes: SceneItem[];
}

export type RenderProps = {
  themeId: string;
  subtitleStyleId: SubtitleStyleId;
  hideSubtitle: boolean;
  highlightKeywords?: string[];
  storyboard: StoryboardData;
  subtitles: SubtitleItem[];
  [key: string]: unknown;
};
