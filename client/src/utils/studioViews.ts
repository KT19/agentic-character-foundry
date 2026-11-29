import type { StudioPreview } from '@/types/studio';

export interface StudioViewOption {
  id: string;
  label: string;
  group: 'motion' | 'full' | 'detail' | '3d';
}

const KNOWN_VIEW_LABELS: Record<string, { label: string; group: StudioViewOption['group'] }> = {
  frame: { label: 'Motion Frame', group: 'motion' },
  full_front: { label: 'Front', group: 'full' },
  full_three_quarter: { label: '3/4 View', group: 'full' },
  full_side: { label: 'Side', group: 'full' },
  full_back: { label: 'Back', group: 'full' },
  bust_front: { label: 'Bust Front', group: 'detail' },
  bust_three_quarter: { label: 'Bust 3/4', group: 'detail' },
  bust_profile: { label: 'Bust Profile', group: 'detail' },
  model: { label: '3D Model', group: '3d' },
};

const PRIORITY_ORDER = [
  'frame',
  'full_front',
  'full_three_quarter',
  'full_side',
  'full_back',
  'bust_front',
  'bust_three_quarter',
  'bust_profile',
];

function humanizeViewKey(key: string): string {
  return key
    .split('_')
    .filter(Boolean)
    .map((part) => part[0].toUpperCase() + part.slice(1))
    .join(' ');
}

export function buildViewOptions(
  current: StudioPreview | null,
  candidate: StudioPreview | null,
): StudioViewOption[] {
  const stillKeys = new Set<string>();
  const primary = current ?? candidate;
  if (primary) {
    for (const key of Object.keys(primary.stills)) {
      if (!candidate || candidate.stills[key]) {
        stillKeys.add(key);
      }
    }
  }

  const allKeys = new Set<string>(['frame', ...stillKeys, 'model']);
  const ordered = [
    ...PRIORITY_ORDER.filter((key) => allKeys.has(key)),
    ...[...allKeys].filter((key) => !PRIORITY_ORDER.includes(key) && key !== 'model').sort(),
    'model',
  ];

  return ordered.map((id) => {
    const known = KNOWN_VIEW_LABELS[id];
    return {
      id,
      label: known?.label ?? humanizeViewKey(id),
      group: known?.group ?? (id.startsWith('full_') ? 'full' : 'detail'),
    };
  });
}
