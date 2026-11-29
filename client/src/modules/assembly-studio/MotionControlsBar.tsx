import { useEffect, useMemo, useState } from 'react';
import { ActionIcon, Button, Group, NumberInput, Slider, Text, Tooltip } from '@mantine/core';
import { ChevronLeft, ChevronRight, Film, Pause, Play, Square } from 'lucide-react';
import type { Motion, StudioClipReview, StudioPreview } from '@/types/studio';

interface MotionControlsBarProps {
  clip: StudioClipReview;
  motion: Motion;
  builds: readonly [StudioPreview | null, StudioPreview | null];
  activeFrame: number;
  playbackMode: boolean;
  playing: boolean;
  stillPending: boolean;
  videoPending: boolean;
  error: Error | null;
  onInspectFrame: (frame: number) => void;
  onStepFrame: (delta: number) => void;
  onTogglePlayback: () => void;
  onEnterPlayback: () => void;
  onExitPlayback: () => void;
}

export function MotionControlsBar({
  clip,
  motion,
  builds,
  activeFrame,
  playbackMode,
  playing,
  stillPending,
  videoPending,
  error,
  onInspectFrame,
  onStepFrame,
  onTogglePlayback,
  onEnterPlayback,
  onExitPlayback,
}: MotionControlsBarProps) {
  const [scrubFrame, setScrubFrame] = useState<number | null>(null);

  useEffect(() => {
    setScrubFrame(null);
  }, [activeFrame, playbackMode]);

  const displayedFrame = scrubFrame ?? activeFrame;

  const flaggedFrames = useMemo(() => {
    const frames = new Set<number>();
    for (const build of builds) {
      const review = build?.reviews[motion];
      if (!review) continue;
      for (const issue of review.issues) {
        for (const f of issue.frames) frames.add(f);
      }
    }
    return [...frames].sort((a, b) => a - b);
  }, [builds, motion]);

  return (
    <div className="shrink-0 space-y-1.5 border-b border-zinc-800 bg-[#18181f] px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        {playbackMode && (
          <Button
            size="xs"
            variant="light"
            color="violet"
            leftSection={playing ? <Pause size={13} /> : <Play size={13} />}
            onClick={onTogglePlayback}
          >
            {playing ? 'Pause' : 'Play'}
          </Button>
        )}

        <Group gap={4}>
          <Tooltip label="Previous frame (←)" openDelay={300}>
            <ActionIcon
              size="sm"
              variant="default"
              aria-label="Previous frame"
              disabled={stillPending || activeFrame <= 1}
              onClick={() => onStepFrame(-1)}
            >
              <ChevronLeft size={14} />
            </ActionIcon>
          </Tooltip>
          <NumberInput
            size="xs"
            w={64}
            aria-label="Frame"
            min={1}
            max={clip.frames}
            value={displayedFrame}
            hideControls
            onChange={(val) => {
              if (typeof val === 'number' && !Number.isNaN(val)) onInspectFrame(val);
            }}
            styles={{ input: { textAlign: 'center', fontVariantNumeric: 'tabular-nums' } }}
          />
          <Text size="xs" c="dimmed" className="tabular-nums">
            / {clip.frames}
          </Text>
          <Tooltip label="Next frame (→)" openDelay={300}>
            <ActionIcon
              size="sm"
              variant="default"
              aria-label="Next frame"
              disabled={stillPending || activeFrame >= clip.frames}
              onClick={() => onStepFrame(1)}
            >
              <ChevronRight size={14} />
            </ActionIcon>
          </Tooltip>
        </Group>

        <div className="relative min-w-[140px] flex-1 px-1">
          <Slider
            size="xs"
            color="violet"
            min={1}
            max={Math.max(1, clip.frames)}
            value={displayedFrame}
            label={(v) => `Frame ${v}`}
            onChange={(v) => {
              if (playbackMode) {
                onInspectFrame(v);
              } else {
                setScrubFrame(v);
              }
            }}
            onChangeEnd={(v) => {
              if (!playbackMode) {
                setScrubFrame(null);
                if (v !== activeFrame) onInspectFrame(v);
              }
            }}
          />
          {clip.frames > 1 && flaggedFrames.length > 0 && (
            <div className="pointer-events-none relative mt-1 h-1.5 w-full">
              {flaggedFrames.map((f) => {
                const pct = ((f - 1) / (clip.frames - 1)) * 100;
                return (
                  <button
                    key={f}
                    type="button"
                    title={`Flagged frame ${f}`}
                    style={{ left: `${pct}%` }}
                    className="pointer-events-auto absolute top-0 h-1.5 w-1.5 -translate-x-1/2 rounded-full bg-amber-400 hover:scale-150"
                    onClick={() => onInspectFrame(f)}
                  />
                );
              })}
            </div>
          )}
        </div>

        {(stillPending || videoPending) && (
          <Text size="xs" c="dimmed">
            {videoPending ? 'Rendering MP4…' : `Rendering F${activeFrame}…`}
          </Text>
        )}

        {motion !== 'idle' &&
          (playbackMode ? (
            <Button size="xs" variant="subtle" color="gray" leftSection={<Square size={12} />} onClick={onExitPlayback}>
              Frame Mode
            </Button>
          ) : (
            <Button
              size="xs"
              variant="light"
              color="violet"
              leftSection={<Film size={13} />}
              loading={videoPending}
              onClick={onEnterPlayback}
            >
              Load Video
            </Button>
          ))}
      </div>

      {error && (
        <Text size="xs" c="yellow">
          {error.message}
        </Text>
      )}
    </div>
  );
}
