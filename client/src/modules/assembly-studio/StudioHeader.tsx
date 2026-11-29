import { Badge, Button, Group, SegmentedControl, Select, Text, Tooltip } from '@mantine/core';
import { Box, History, Image as ImageIcon, Package } from 'lucide-react';
import type { Motion, StudioCharacter, StudioPreview } from '@/types/studio';
import { motionLabel } from '@/utils/studioSettings';

interface StudioHeaderProps {
  characters: StudioCharacter[];
  selectedCharacterId: string;
  motions: Motion[];
  motion: Motion;
  history: StudioPreview[];
  selectedCandidateId: string | null;
  hasReferences: boolean;
  showReference: boolean;
  isDirty: boolean;
  disabled: boolean;
  onSelectCharacter: (id: string) => void;
  onSelectMotion: (motion: Motion) => void;
  onSelectHistory: (preview: StudioPreview) => void;
  onToggleReference: () => void;
  onOpenDeliver: () => void;
}

export function StudioHeader({
  characters,
  selectedCharacterId,
  motions,
  motion,
  history,
  selectedCandidateId,
  hasReferences,
  showReference,
  isDirty,
  disabled,
  onSelectCharacter,
  onSelectMotion,
  onSelectHistory,
  onToggleReference,
  onOpenDeliver,
}: StudioHeaderProps) {
  const historyOptions = history.map((item, idx) => {
    const time = item.created_at
      ? new Date(item.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      : '';
    const issueCount = item.reviews[item.motion]?.issues.length ?? 0;
    const statusTag = issueCount > 0 ? `${issueCount} warn` : 'clear';
    return {
      value: item.build_id,
      label: `#${history.length - idx} ${item.build_id.slice(-6)} · ${statusTag}${time ? ` (${time})` : ''}`,
    };
  });

  return (
    <header className="shrink-0 border-b border-zinc-800 bg-[#141419] px-4 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Group gap="sm">
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-violet-500/20 text-violet-300">
            <Box size={16} />
          </div>
          <Text fw={600} size="sm" className="tracking-wide text-zinc-100">
            Character Foundry
          </Text>
          <Badge size="xs" variant="light" color="violet">
            Studio
          </Badge>
          {characters.length > 0 && (
            <Select
              size="xs"
              w={150}
              aria-label="Character"
              disabled={disabled}
              value={selectedCharacterId}
              data={characters.map((c) => ({ value: c.id, label: c.name }))}
              onChange={(val) => val && onSelectCharacter(val)}
            />
          )}
        </Group>

        <Group gap="sm">
          {motions.length > 0 && (
            <SegmentedControl
              size="xs"
              disabled={disabled}
              value={motion}
              data={motions.map((clip) => ({ value: clip, label: motionLabel(clip) }))}
              onChange={(val) => onSelectMotion(val as Motion)}
            />
          )}
          {historyOptions.length > 0 && (
            <Select
              size="xs"
              w={210}
              aria-label="Candidate history"
              placeholder="Candidate history"
              leftSection={<History size={13} />}
              disabled={disabled}
              value={selectedCandidateId}
              data={historyOptions}
              onChange={(buildId) => {
                const found = history.find((item) => item.build_id === buildId);
                if (found) onSelectHistory(found);
              }}
            />
          )}
          {hasReferences && (
            <Button
              size="xs"
              variant={showReference ? 'light' : 'default'}
              color={showReference ? 'violet' : 'gray'}
              leftSection={<ImageIcon size={13} />}
              onClick={onToggleReference}
            >
              Reference
            </Button>
          )}
          <Tooltip
            label={isDirty ? 'Apply your edits to recipe.json before saving a delivery' : 'Save .blend / .glb to deliverables/'}
            openDelay={250}
          >
            <Button
              size="xs"
              variant="light"
              color="teal"
              leftSection={<Package size={13} />}
              disabled={disabled || isDirty}
              onClick={onOpenDeliver}
            >
              Deliver
            </Button>
          </Tooltip>
        </Group>
      </div>
    </header>
  );
}
