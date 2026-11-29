import { useRef, useState } from 'react';
import { ActionIcon, Badge, Button, Group, Text, Tooltip } from '@mantine/core';
import { Maximize2, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import { useStudioStore } from '@/store/useStudioStore';
import type { Motion, StudioPreview } from '@/types/studio';
import { InspectionSummaryBar } from './InspectionSummaryBar';

interface ImageComparisonViewerProps {
  builds: readonly [StudioPreview | null, StudioPreview | null];
  urls: readonly [string | null, string | null];
  motion: Motion;
  onSeekFrame?: (frame: number) => void;
  onOpenReport: (title: string, url: string) => void;
}

const SIDE_LABELS = ['Saved', 'Candidate'] as const;

export function ImageComparisonViewer({
  builds,
  urls,
  motion,
  onSeekFrame,
  onOpenReport,
}: ImageComparisonViewerProps) {
  const compareMode = useStudioStore((s) => s.compareMode);
  const wipePercent = useStudioStore((s) => s.wipePercent);
  const imageZoom = useStudioStore((s) => s.imageZoom);
  const imagePan = useStudioStore((s) => s.imagePan);
  const setWipePercent = useStudioStore((s) => s.setWipePercent);
  const setImageZoom = useStudioStore((s) => s.setImageZoom);
  const setImagePan = useStudioStore((s) => s.setImagePan);
  const resetImageTransform = useStudioStore((s) => s.resetImageTransform);

  const [showingSavedInToggle, setShowingSavedInToggle] = useState(false);
  const dragRef = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);

  const handleWheel = (event: React.WheelEvent) => {
    if (!event.ctrlKey && !event.metaKey && imageZoom === 1 && event.deltaY > 0) return;
    event.preventDefault();
    const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
    const nextZoom = Math.max(1, Math.min(5, Number((imageZoom * factor).toFixed(2))));
    setImageZoom(nextZoom);
    if (nextZoom === 1) setImagePan({ x: 0, y: 0 });
  };

  const handlePointerDown = (event: React.PointerEvent) => {
    if (imageZoom <= 1) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = { x: event.clientX, y: event.clientY, panX: imagePan.x, panY: imagePan.y };
  };

  const handlePointerMove = (event: React.PointerEvent) => {
    if (!dragRef.current) return;
    setImagePan({
      x: dragRef.current.panX + (event.clientX - dragRef.current.x),
      y: dragRef.current.panY + (event.clientY - dragRef.current.y),
    });
  };

  const handlePointerUp = () => {
    dragRef.current = null;
  };

  const imageStyle: React.CSSProperties = {
    transform: `translate(${imagePan.x}px, ${imagePan.y}px) scale(${imageZoom})`,
    transformOrigin: 'center center',
  };

  const bothReady = Boolean(urls[0] && urls[1]);
  const zoomToolbar = (
    <div className="absolute right-2.5 top-2.5 z-20 flex items-center gap-1 rounded-md border border-zinc-700/80 bg-zinc-900/85 px-1.5 py-1 backdrop-blur-sm">
      <Tooltip label="Zoom out">
        <ActionIcon size="xs" variant="subtle" color="gray" onClick={() => setImageZoom(imageZoom / 1.25)}>
          <ZoomOut size={12} />
        </ActionIcon>
      </Tooltip>
      <Text size="11px" className="min-w-9 text-center tabular-nums text-zinc-300">
        {Math.round(imageZoom * 100)}%
      </Text>
      <Tooltip label="Zoom in">
        <ActionIcon size="xs" variant="subtle" color="gray" onClick={() => setImageZoom(imageZoom * 1.25)}>
          <ZoomIn size={12} />
        </ActionIcon>
      </Tooltip>
      {imageZoom > 1 && (
        <Tooltip label="Reset zoom">
          <ActionIcon size="xs" variant="subtle" color="gray" onClick={resetImageTransform}>
            <Maximize2 size={12} />
          </ActionIcon>
        </Tooltip>
      )}
    </div>
  );

  if (compareMode !== 'side-by-side' && bothReady) {
    return (
      <div className="flex min-h-0 flex-1 flex-col">
        <div
          className={`relative min-h-0 flex-1 overflow-hidden bg-[#1e1e26] select-none ${
            imageZoom > 1 ? 'cursor-grab active:cursor-grabbing' : ''
          }`}
          onWheel={handleWheel}
          onPointerDown={(e) => {
            if (compareMode === 'toggle' && imageZoom === 1) {
              setShowingSavedInToggle(true);
            } else {
              handlePointerDown(e);
            }
          }}
          onPointerMove={handlePointerMove}
          onPointerUp={() => {
            setShowingSavedInToggle(false);
            handlePointerUp();
          }}
          onPointerLeave={() => {
            setShowingSavedInToggle(false);
            handlePointerUp();
          }}
        >
          {zoomToolbar}
          {compareMode === 'wipe' ? (
            <>
              <div className="flex h-full w-full items-center justify-center p-2">
                <div
                  style={imageStyle}
                  className="relative inline-flex max-h-full max-w-full items-center justify-center"
                >
                  <img
                    src={urls[1]!}
                    alt="Candidate"
                    draggable={false}
                    className="block max-h-full max-w-full object-contain"
                  />
                  <div
                    style={{ clipPath: `inset(0 ${100 - wipePercent}% 0 0)` }}
                    className="pointer-events-none absolute inset-0"
                  >
                    <img
                      src={urls[0]!}
                      alt="Saved"
                      draggable={false}
                      className="block h-full w-full object-contain"
                    />
                  </div>
                  <div
                    style={{ left: `${wipePercent}%` }}
                    className="pointer-events-none absolute inset-y-0 z-10 w-0.5 bg-violet-400 shadow-[0_0_8px_rgba(167,139,250,0.9)]"
                  />
                </div>
              </div>

              <div className="absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-2 rounded-md border border-zinc-700/80 bg-zinc-900/90 px-3 py-1.5 backdrop-blur-sm">
                <input
                  aria-label="Wipe comparison slider"
                  type="range"
                  min={0}
                  max={100}
                  value={wipePercent}
                  onChange={(e) => setWipePercent(Number(e.currentTarget.value))}
                  className="w-56 accent-violet-400"
                />
                <Text size="11px" className="min-w-8 text-right tabular-nums text-zinc-300">
                  {Math.round(wipePercent)}%
                </Text>
                <Tooltip label="Reset wipe to 50%" openDelay={250}>
                  <Button
                    size="compact-xs"
                    variant="subtle"
                    color="gray"
                    leftSection={<RotateCcw size={11} />}
                    disabled={wipePercent === 50}
                    onClick={() => setWipePercent(50)}
                  >
                    50%
                  </Button>
                </Tooltip>
              </div>
              <Badge size="xs" color="dark" className="absolute left-3 top-3 z-10">
                Saved (Left)
              </Badge>
              <Badge size="xs" color="violet" className="absolute right-3 bottom-3 z-10">
                Candidate (Right)
              </Badge>
            </>
          ) : (
            <>
              <img
                src={showingSavedInToggle ? urls[0]! : urls[1]!}
                alt={showingSavedInToggle ? 'Saved' : 'Candidate'}
                draggable={false}
                style={imageStyle}
                className="h-full w-full object-contain"
              />
              <Badge
                size="sm"
                color={showingSavedInToggle ? 'gray' : 'violet'}
                className="absolute left-3 top-3 z-10"
              >
                {showingSavedInToggle ? 'Saved (Holding)' : 'Candidate — Hold canvas to compare Saved'}
              </Badge>
            </>
          )}
        </div>
        <div className="grid shrink-0 grid-cols-2 divide-x divide-zinc-800">
          {builds.map(
            (preview, idx) =>
              preview && (
                <InspectionSummaryBar
                  key={SIDE_LABELS[idx]}
                  label={SIDE_LABELS[idx]}
                  preview={preview}
                  motion={motion}
                  onSeekFrame={onSeekFrame}
                  onOpenReport={onOpenReport}
                />
              ),
          )}
        </div>
      </div>
    );
  }

  return (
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

          <div
            className={`relative min-h-0 flex-1 overflow-hidden bg-[#1e1e26] select-none ${
              imageZoom > 1 ? 'cursor-grab active:cursor-grabbing' : ''
            }`}
            onWheel={handleWheel}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            onPointerLeave={handlePointerUp}
          >
            {idx === 1 && zoomToolbar}
            {urls[idx] ? (
              <img
                src={urls[idx]!}
                alt={`${SIDE_LABELS[idx]} view`}
                draggable={false}
                style={imageStyle}
                className="h-full w-full object-contain"
              />
            ) : (
              <div className="grid h-full place-items-center px-6 text-center">
                <Text size="xs" c="dimmed">
                  {idx === 0
                    ? 'Build the saved baseline for this motion to start comparing.'
                    : 'Adjust parameters in the Inspector and click Build Preview.'}
                </Text>
              </div>
            )}
          </div>

          {preview && (
            <InspectionSummaryBar
              label={SIDE_LABELS[idx]}
              preview={preview}
              motion={motion}
              onSeekFrame={onSeekFrame}
              onOpenReport={onOpenReport}
            />
          )}
        </div>
      ))}
    </div>
  );
}
