import { lazy, Suspense, useMemo, useState } from 'react';
import { Badge, Button, Group, SegmentedControl, Text } from '@mantine/core';
import { useMotionMedia } from '@/hooks/useMotionMedia';
import { useStudioStore } from '@/store/useStudioStore';
import type { CompareMode, ComponentsMap, Motion, StudioPreview } from '@/types/studio';
import { diffComponentSettings, motionLabel } from '@/utils/studioSettings';
import { buildViewOptions } from '@/utils/studioViews';
import { ImageComparisonViewer } from './ImageComparisonViewer';
import { InspectionReportDrawer } from './InspectionReportDrawer';
import { InspectionSummaryBar } from './InspectionSummaryBar';
import { MotionControlsBar } from './MotionControlsBar';

const ModelComparisonViewer = lazy(() =>
  import('./ModelComparisonViewer').then((mod) => ({ default: mod.ModelComparisonViewer })),
);

interface PreviewStageProps {
  characterId: string;
  current: StudioPreview | null;
  candidate: StudioPreview | null;
  components: ComponentsMap;
  motion: Motion;
  frame?: number;
  onFrameChange: (frame: number) => void;
}

const SIDE_LABELS = ['Saved', 'Candidate'] as const;

export function PreviewStage({
  characterId,
  current,
  candidate,
  components,
  motion,
  frame,
  onFrameChange,
}: PreviewStageProps) {
  const activeView = useStudioStore((s) => s.activeView);
  const setActiveView = useStudioStore((s) => s.setActiveView);
  const compareMode = useStudioStore((s) => s.compareMode);
  const setCompareMode = useStudioStore((s) => s.setCompareMode);

  const [reportDrawer, setReportDrawer] = useState<{ title: string; url: string } | null>(null);
  const builds = useMemo(() => [current, candidate] as const, [current, candidate]);
  const viewOptions = useMemo(() => buildViewOptions(current, candidate), [current, candidate]);
  const effectiveView = viewOptions.some((opt) => opt.id === activeView) ? activeView : 'frame';

  const builtDiffs = useMemo(() => {
    const baselineSettings = current?.component_settings ?? {};
    return diffComponentSettings(components, baselineSettings, candidate?.component_settings);
  }, [components, current, candidate]);

  const media = useMotionMedia({
    characterId,
    builds,
    motion,
    initialFrame: frame,
    onFrameChange,
  });

  const isFrameView = effectiveView === 'frame';
  const isModelView = effectiveView === 'model';
  const stillUrls = useMemo(
    () =>
      isFrameView
        ? media.stillUrls
        : ([current?.stills[effectiveView] ?? null, candidate?.stills[effectiveView] ?? null] as const),
    [isFrameView, media.stillUrls, current, candidate, effectiveView],
  );

  return (
    <section className="flex h-full min-h-0 flex-col bg-[#111116]">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-[#141419] px-3 py-2">
        <Group gap={4} wrap="wrap">
          {viewOptions.map((opt) => (
            <Button
              key={opt.id}
              size="compact-xs"
              variant={effectiveView === opt.id ? 'light' : 'subtle'}
              color={effectiveView === opt.id ? 'violet' : 'gray'}
              onClick={() => setActiveView(opt.id)}
            >
              {opt.label}
            </Button>
          ))}
        </Group>

        {!isModelView && !media.playbackMode && (
          <SegmentedControl
            size="xs"
            value={compareMode}
            data={[
              { value: 'side-by-side', label: 'Split' },
              { value: 'wipe', label: 'Wipe' },
              { value: 'toggle', label: 'Hold' },
            ]}
            onChange={(val) => setCompareMode(val as CompareMode)}
          />
        )}
      </div>

      {builtDiffs.length > 0 && (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-zinc-800 bg-[#16161e] px-3 py-1.5 text-xs">
          <Text size="11px" fw={600} c="dimmed">
            Candidate Diff:
          </Text>
          {builtDiffs.map((diff) => (
            <Badge
              key={diff.id}
              size="xs"
              variant="light"
              color="violet"
              className={diff.reviewView ? 'cursor-pointer' : undefined}
              onClick={() => {
                if (diff.reviewView && viewOptions.some((o) => o.id === diff.reviewView)) {
                  setActiveView(diff.reviewView);
                }
              }}
            >
              {diff.label}: {diff.saved} → {diff.value} {diff.unit}
            </Badge>
          ))}
        </div>
      )}

      {isFrameView && media.clip && (
        <MotionControlsBar
          clip={media.clip}
          motion={motion}
          builds={builds}
          activeFrame={media.activeFrame}
          playbackMode={media.playbackMode}
          playing={media.playing}
          stillPending={media.stillPending}
          videoPending={media.videoPending}
          error={media.error}
          onInspectFrame={media.inspectFrame}
          onStepFrame={media.stepFrame}
          onTogglePlayback={media.togglePlayback}
          onEnterPlayback={media.enterPlayback}
          onExitPlayback={media.exitPlayback}
        />
      )}

      {isModelView ? (
        <Suspense
          fallback={
            <div className="grid flex-1 place-items-center">
              <Text size="xs" c="dimmed">
                Loading 3D viewer…
              </Text>
            </div>
          }
        >
          <ModelComparisonViewer
            builds={builds}
            onOpenReport={(title, url) => setReportDrawer({ title, url })}
          />
        </Suspense>
      ) : isFrameView && media.playbackMode ? (
        <div className="grid min-h-0 flex-1 grid-cols-1 gap-px bg-zinc-800 md:grid-cols-2">
          {builds.map((preview, idx) => (
            <div key={SIDE_LABELS[idx]} className="flex min-h-0 flex-col bg-[#16161d]">
              <Group justify="space-between" className="shrink-0 border-b border-zinc-800/80 px-3 py-1.5">
                <Badge size="xs" color={idx === 0 ? 'gray' : 'violet'} variant="light">
                  {SIDE_LABELS[idx]}
                </Badge>
                {preview && (
                  <Text size="11px" c="dimmed" className="font-mono">
                    {preview.build_id}
                  </Text>
                )}
              </Group>
              <div className="relative min-h-0 flex-1 bg-[#1e1e26]">
                {media.videoUrls[idx] ? (
                  <video
                    ref={(el) => {
                      media.videoRefs.current[idx] = el;
                    }}
                    preload="auto"
                    muted
                    playsInline
                    aria-label={`${SIDE_LABELS[idx]} ${motionLabel(motion)}`}
                    className="h-full w-full object-contain"
                    src={media.videoUrls[idx]!}
                    onLoadedMetadata={(e) => {
                      if (media.clip) e.currentTarget.currentTime = (media.activeFrame - 0.5) / media.clip.fps;
                    }}
                    onEnded={idx === 0 ? () => media.clip && media.seek(media.clip.frames) : undefined}
                    onTimeUpdate={
                      idx === 0
                        ? (e) => {
                            if (media.clip && !e.currentTarget.paused) {
                              media.setPlaybackFrame(
                                Math.min(
                                  media.clip.frames,
                                  Math.floor(e.currentTarget.currentTime * media.clip.fps) + 1,
                                ),
                              );
                            }
                          }
                        : undefined
                    }
                  />
                ) : (
                  <div className="grid h-full place-items-center">
                    <Text size="xs" c="dimmed">
                      No video available
                    </Text>
                  </div>
                )}
              </div>
              {preview && (
                <InspectionSummaryBar
                  label={SIDE_LABELS[idx]}
                  preview={preview}
                  motion={motion}
                  onSeekFrame={media.inspectFrame}
                  onOpenReport={(title, url) => setReportDrawer({ title, url })}
                />
              )}
            </div>
          ))}
        </div>
      ) : (
        <ImageComparisonViewer
          builds={builds}
          urls={stillUrls}
          motion={isFrameView ? motion : 'idle'}
          onSeekFrame={isFrameView ? media.inspectFrame : undefined}
          onOpenReport={(title, url) => setReportDrawer({ title, url })}
        />
      )}

      <InspectionReportDrawer
        opened={Boolean(reportDrawer)}
        title={reportDrawer?.title ?? ''}
        reportUrl={reportDrawer?.url ?? null}
        onClose={() => setReportDrawer(null)}
        onSeekFrame={isFrameView ? media.inspectFrame : undefined}
      />
    </section>
  );
}
