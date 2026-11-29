import { useCallback, useEffect, useRef, useState } from 'react';
import { keepPreviousData, skipToken, useMutation, useQueries } from '@tanstack/react-query';
import { queryKeys } from '@/store/queryKeys';
import type { Motion, StudioPreview } from '@/types/studio';
import { studioApi } from '@/utils/studioApi';

interface UseMotionMediaParams {
  characterId: string;
  builds: readonly [StudioPreview | null, StudioPreview | null];
  motion: Motion;
  initialFrame?: number;
  onFrameChange: (frame: number) => void;
}

export function useMotionMedia({
  characterId,
  builds,
  motion,
  initialFrame,
  onFrameChange,
}: UseMotionMediaParams) {
  const reference = builds[0] ?? builds[1];
  const clip = reference?.reviews[motion];
  const totalFrames = clip?.frames ?? 1;
  const [stillFrame, setStillFrame] = useState(initialFrame ?? reference?.frame ?? 1);
  const [playbackFrame, setPlaybackFrame] = useState(stillFrame);
  const [playbackMode, setPlaybackMode] = useState(false);
  const [playing, setPlaying] = useState(false);
  const videoRefs = useRef<(HTMLVideoElement | null)[]>([]);

  const stills = useQueries({
    queries: builds.map((build) => ({
      queryKey: queryKeys.studioFrame(build?.build_id, stillFrame),
      queryFn: build
        ? async () => (await studioApi.media(characterId, build.build_id, stillFrame)).url
        : skipToken,
      initialData: build?.frame === stillFrame ? build.frame_url : undefined,
      placeholderData: keepPreviousData,
      enabled: !playbackMode,
      staleTime: Infinity,
    })),
  });

  const videos = useMutation({
    mutationFn: () =>
      Promise.all(
        builds.map(async (build) =>
          build ? (await studioApi.media(characterId, build.build_id)).url : undefined,
        ),
      ),
    onSuccess: () => {
      setPlaybackFrame(stillFrame);
      setPlaybackMode(true);
    },
  });

  const pause = useCallback(() => {
    videoRefs.current.forEach((video) => video?.pause());
    setPlaying(false);
  }, []);

  const seek = useCallback(
    (frame: number) => {
      if (!clip) return;
      const clamped = Math.max(1, Math.min(clip.frames, frame));
      pause();
      for (const video of videoRefs.current) {
        if (video) video.currentTime = (clamped - 0.5) / clip.fps;
      }
      setPlaybackFrame(clamped);
    },
    [clip, pause],
  );

  const inspectFrame = useCallback(
    (frame: number) => {
      const clamped = Math.max(1, Math.min(totalFrames, frame));
      if (playbackMode) {
        seek(clamped);
      } else {
        setStillFrame(clamped);
        onFrameChange(clamped);
      }
    },
    [totalFrames, playbackMode, seek, onFrameChange],
  );

  const stepFrame = useCallback(
    (delta: number) => {
      const base = playbackMode ? playbackFrame : stillFrame;
      inspectFrame(base + delta);
    },
    [playbackMode, playbackFrame, stillFrame, inspectFrame],
  );

  const togglePlayback = useCallback(() => {
    if (playing) {
      pause();
      return;
    }
    if (playbackFrame >= totalFrames) seek(1);
    setPlaying(true);
    void Promise.all(videoRefs.current.map((video) => video?.play())).catch(pause);
  }, [playing, pause, playbackFrame, totalFrames, seek]);

  const enterPlayback = useCallback(() => {
    if (videos.data) {
      setPlaybackFrame(stillFrame);
      setPlaybackMode(true);
    } else {
      videos.mutate();
    }
  }, [videos, stillFrame]);

  const exitPlayback = useCallback(() => {
    pause();
    setPlaybackMode(false);
  }, [pause]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        stepFrame(-1);
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        stepFrame(1);
      } else if (event.key === ' ' && playbackMode) {
        event.preventDefault();
        togglePlayback();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [stepFrame, playbackMode, togglePlayback]);

  return {
    clip,
    activeFrame: playbackMode ? playbackFrame : stillFrame,
    playbackMode,
    playing,
    videoRefs,
    stillUrls: [stills[0].data ?? null, stills[1].data ?? null] as const,
    videoUrls: [videos.data?.[0] ?? null, videos.data?.[1] ?? null] as const,
    stillPending: stills.some((q) => q.isFetching),
    videoPending: videos.isPending,
    error: videos.error ?? stills.find((q) => q.error)?.error ?? null,
    inspectFrame,
    stepFrame,
    seek,
    setPlaybackFrame,
    togglePlayback,
    enterPlayback,
    exitPlayback,
  };
}
