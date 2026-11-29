import { Badge, Button, Group, Text } from '@mantine/core';
import { AlertTriangle, CheckCircle2, FileText } from 'lucide-react';
import type { Motion, StudioPreview } from '@/types/studio';
import { motionLabel } from '@/utils/studioSettings';

interface InspectionSummaryBarProps {
  label: string;
  preview: StudioPreview;
  motion: Motion;
  onSeekFrame?: (frame: number) => void;
  onOpenReport: (title: string, url: string) => void;
}

export function InspectionSummaryBar({
  label,
  preview,
  motion,
  onSeekFrame,
  onOpenReport,
}: InspectionSummaryBarProps) {
  const review = preview.reviews[motion];
  if (!review) return null;
  const hasIssues = review.issues.length > 0;

  return (
    <div className="space-y-1.5 border-t border-zinc-800 bg-[#141419] px-3 py-2 text-xs">
      <Group justify="space-between" gap="xs">
        <Group gap={6}>
          {hasIssues ? (
            <Badge size="xs" color="yellow" variant="light" leftSection={<AlertTriangle size={11} />}>
              {review.issues.length} flagged
            </Badge>
          ) : (
            <Badge size="xs" color="teal" variant="light" leftSection={<CheckCircle2 size={11} />}>
              Clear
            </Badge>
          )}
          <Text size="11px" c="dimmed">
            {review.frames} {motionLabel(motion)} frames
          </Text>
          {motion === 'jump' && preview.jump_apex_cm !== null && (
            <Text size="11px" className="text-zinc-300">
              · Apex {preview.jump_apex_cm} cm
              {preview.jump_apex_frame !== null && onSeekFrame && (
                <button
                  type="button"
                  className="ml-1 text-violet-300 underline underline-offset-2 hover:text-violet-200"
                  onClick={() => onSeekFrame(preview.jump_apex_frame!)}
                >
                  (F{preview.jump_apex_frame})
                </button>
              )}
            </Text>
          )}
        </Group>

        <Button
          size="compact-xs"
          variant="subtle"
          color="gray"
          leftSection={<FileText size={12} />}
          onClick={() => onOpenReport(`${label} · ${motionLabel(motion)}`, review.report_url)}
        >
          Report
        </Button>
      </Group>

      {hasIssues && (
        <div className="flex flex-wrap gap-1">
          {review.issues.slice(0, 4).map((issue) => (
            <Badge
              key={issue.name}
              size="xs"
              variant="outline"
              color="yellow"
              className={onSeekFrame && issue.frames[0] !== undefined ? 'cursor-pointer' : undefined}
              onClick={() => {
                if (onSeekFrame && issue.frames[0] !== undefined) onSeekFrame(issue.frames[0]);
              }}
            >
              {issue.name.replace(/^physics\//, '')}
              {issue.frames[0] !== undefined ? ` · F${issue.frames[0]}` : ''}
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
