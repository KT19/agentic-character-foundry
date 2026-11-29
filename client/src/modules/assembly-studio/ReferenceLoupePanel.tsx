import { useRef, useState } from 'react';
import { ActionIcon, Group, Select, Text, Tooltip } from '@mantine/core';
import { Image as ImageIcon, Maximize2, X, ZoomIn, ZoomOut } from 'lucide-react';
import type { StudioReferenceImage } from '@/types/studio';

interface ReferenceLoupePanelProps {
  images: StudioReferenceImage[];
  onClose: () => void;
}

export function ReferenceLoupePanel({ images, onClose }: ReferenceLoupePanelProps) {
  const [selectedName, setSelectedName] = useState(images[0]?.name ?? '');
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ x: number; y: number; panX: number; panY: number } | null>(null);

  const active = images.find((img) => img.name === selectedName) ?? images[0];
  if (!active) return null;

  const updateZoom = (next: number) => {
    const clamped = Math.max(1, Math.min(6, Number(next.toFixed(2))));
    setZoom(clamped);
    if (clamped === 1) setPan({ x: 0, y: 0 });
  };

  const reset = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };

  return (
    <aside className="flex h-full min-h-0 flex-col border-r border-zinc-800 bg-[#141419]">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-zinc-800 px-3 py-2">
        <Group gap={6}>
          <ImageIcon size={14} className="text-violet-400" />
          <Text fw={600} size="xs" className="text-zinc-200">
            Reference
          </Text>
        </Group>
        <Group gap={4}>
          {images.length > 1 && (
            <Select
              size="xs"
              w={130}
              aria-label="Reference image"
              value={active.name}
              data={images.map((img) => ({ value: img.name, label: img.name }))}
              onChange={(val) => {
                if (val) {
                  setSelectedName(val);
                  reset();
                }
              }}
            />
          )}
          <ActionIcon size="xs" variant="subtle" color="gray" aria-label="Close reference" onClick={onClose}>
            <X size={14} />
          </ActionIcon>
        </Group>
      </div>

      <div
        className={`relative min-h-0 flex-1 overflow-hidden bg-[#1a1a22] select-none ${
          zoom > 1 ? 'cursor-grab active:cursor-grabbing' : 'cursor-zoom-in'
        }`}
        onWheel={(e) => {
          e.preventDefault();
          updateZoom(e.deltaY < 0 ? zoom * 1.18 : zoom / 1.18);
        }}
        onPointerDown={(e) => {
          if (zoom <= 1) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          dragRef.current = { x: e.clientX, y: e.clientY, panX: pan.x, panY: pan.y };
        }}
        onPointerMove={(e) => {
          if (!dragRef.current) return;
          setPan({
            x: dragRef.current.panX + (e.clientX - dragRef.current.x),
            y: dragRef.current.panY + (e.clientY - dragRef.current.y),
          });
        }}
        onPointerUp={() => {
          dragRef.current = null;
        }}
        onPointerLeave={() => {
          dragRef.current = null;
        }}
      >
        <img
          src={active.url}
          alt={active.name}
          draggable={false}
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            transformOrigin: 'center center',
          }}
          className="h-full w-full object-contain"
        />

        <div className="absolute bottom-2.5 left-1/2 z-10 flex -translate-x-1/2 items-center gap-1 rounded-md border border-zinc-700/80 bg-zinc-900/90 px-2 py-1 backdrop-blur-sm">
          <Tooltip label="Zoom out">
            <ActionIcon size="xs" variant="subtle" color="gray" onClick={() => updateZoom(zoom / 1.3)}>
              <ZoomOut size={12} />
            </ActionIcon>
          </Tooltip>
          <Text size="11px" className="min-w-9 text-center tabular-nums text-zinc-300">
            {Math.round(zoom * 100)}%
          </Text>
          <Tooltip label="Zoom in">
            <ActionIcon size="xs" variant="subtle" color="gray" onClick={() => updateZoom(zoom * 1.3)}>
              <ZoomIn size={12} />
            </ActionIcon>
          </Tooltip>
          {zoom > 1 && (
            <Tooltip label="Reset view">
              <ActionIcon size="xs" variant="subtle" color="gray" onClick={reset}>
                <Maximize2 size={12} />
              </ActionIcon>
            </Tooltip>
          )}
        </div>
      </div>

      <div className="shrink-0 border-t border-zinc-800 px-3 py-1.5">
        <Text size="10px" c="dimmed">
          Scroll to zoom into details · Drag to pan
        </Text>
      </div>
    </aside>
  );
}
