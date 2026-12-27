import React from 'react';
import { Composition, CalculateMetadataFunction } from 'remotion';
import { RenderProps, StoryboardData } from './types';

/**
 * 动态元数据计算：
 * 彻底告别写死 durationInFrames / width / height / fps，
 * 直接根据传入的 storyboard.json 自动计算画幅、帧率与精确总帧数。
 */
export const calculateVideoMetadata: CalculateMetadataFunction<RenderProps> = ({
  props,
}) => {
  const sb: StoryboardData = props.storyboard;
  const fps = sb.fps && sb.fps > 0 ? Math.round(sb.fps) : 30;
  const width = sb.width && sb.width >= 320 ? Math.round(sb.width) : 1920;
  const height = sb.height && sb.height >= 320 ? Math.round(sb.height) : 1080;

  const lastSceneEnd = (sb.scenes || []).reduce(
    (maxEnd, sc) => Math.max(maxEnd, Number(sc.endSec) || 0),
    0
  );
  const durationSec = Math.max(sb.durationSec || 0, lastSceneEnd, 1);
  const durationInFrames = Math.max(1, Math.ceil(durationSec * fps));

  return {
    durationInFrames,
    fps,
    width,
    height,
  };
};

/**
 * 使用说明：
 * 在具体视频渲染工程中导入你为当前题材设计的 MainVideo 组件与 storyboard.json / subtitles.json，
 * 将 component={MainVideo} 接入下方 Composition，即可自动获得动态画幅、动态帧率与精确时长。
 */
export const createRemotionRoot = (
  MainVideoComponent: React.FC<RenderProps>,
  defaultProps: RenderProps
): React.FC => {
  return () => (
    <Composition
      id="MainVideo"
      component={MainVideoComponent}
      calculateMetadata={calculateVideoMetadata}
      defaultProps={defaultProps}
    />
  );
};
