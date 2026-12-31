export type SubtitleStyleId = string;
export type HighlightStyleId = string;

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

export interface ClickTargetItem {
  /** 全片时间轴上的触发时刻（秒，严格对齐口播说到该操作的词级时刻） */
  atSec: number;
  /** 可选：显式指定该点击提示的退场时刻（秒）；必须严格早于下一次点击的 atSec，杜绝新旧叠压 */
  endSec?: number;
  /** 可选：持续时长（秒，建议克制在 0.6~1.2s，且会被下一次点击自动截断） */
  durationSec?: number;
  /** 可选：显式记录该操作在原视频素材中的精确时刻（秒），用于渲染前校验对齐 */
  mediaSec?: number;
  /** 相对原素材真实画面的精确中心点百分比坐标 (0-100) */
  x: number;
  y: number;
  /** 可选：目标按钮/元素的宽高百分比（0-100） */
  w?: number;
  h?: number;
  /** 可选：画面中对应的真实界面文字/元素名（用于定位核验） */
  targetText?: string;
  /** 可选：提示文案 */
  label?: string;
}

export interface HighlightItem {
  startSec: number;
  endSec: number;
  /** 可选：显式记录对应原视频素材的时刻（秒） */
  mediaSec?: number;
  style: HighlightStyleId;
  color?: string;
  targetText?: string;
  label?: string;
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
  /** 原素材真实像素宽/高（供 MediaStage 严格锁定坐标系，0 偏移） */
  mediaWidth?: number;
  mediaHeight?: number;
  /** 视频素材截取起始秒数 / 结束秒数 / 播放倍率 */
  videoStartSec?: number;
  videoEndSec?: number;
  playbackRate?: number;
  highlightRequired?: boolean;
  zoom?: { enabled?: boolean; focusX: number; focusY: number; scale: number };
  clicks?: ClickTargetItem[];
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
