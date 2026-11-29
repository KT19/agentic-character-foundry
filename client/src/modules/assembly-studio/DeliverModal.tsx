import { useEffect, useState } from 'react';
import { Alert, Badge, Button, Group, Modal, SegmentedControl, Stack, Text, TextInput } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Package } from 'lucide-react';
import { queryKeys } from '@/store/queryKeys';
import type { StudioDeliveryResult } from '@/types/studio';
import { studioApi } from '@/utils/studioApi';

interface DeliverModalProps {
  opened: boolean;
  characterId: string;
  characterName: string;
  existingDeliveries: string[];
  onClose: () => void;
}

function defaultDeliveryId(characterId: string): string {
  const now = new Date();
  const stamp = [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
    String(now.getDate()).padStart(2, '0'),
    '-',
    String(now.getHours()).padStart(2, '0'),
    String(now.getMinutes()).padStart(2, '0'),
  ].join('');
  return `${characterId.replace(/_/g, '-')}-${stamp}`;
}

export function DeliverModal({
  opened,
  characterId,
  characterName,
  existingDeliveries,
  onClose,
}: DeliverModalProps) {
  const queryClient = useQueryClient();
  const [deliveryId, setDeliveryId] = useState(() => defaultDeliveryId(characterId));
  const [mode, setMode] = useState<'fast' | 'full'>('fast');
  const [elapsedSec, setElapsedSec] = useState(0);
  const [result, setResult] = useState<StudioDeliveryResult | null>(null);

  const trimmedId = deliveryId.trim();
  const isDuplicate = !result && existingDeliveries.includes(trimmedId);

  const deliver = useMutation({
    mutationFn: () => studioApi.deliver(characterId, trimmedId, mode === 'full'),
    onSuccess: (data) => {
      setResult(data);
      void queryClient.invalidateQueries({ queryKey: queryKeys.studioProfile(characterId) });
    },
  });

  useEffect(() => {
    if (opened) {
      setDeliveryId(defaultDeliveryId(characterId));
      setResult(null);
      deliver.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened, characterId]);

  useEffect(() => {
    if (!deliver.isPending) {
      setElapsedSec(0);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 500);
    return () => window.clearInterval(timer);
  }, [deliver.isPending]);

  return (
    <Modal
      opened={opened}
      onClose={() => {
        if (!deliver.isPending) onClose();
      }}
      title={
        <Group gap="xs">
          <Package size={16} className="text-violet-400" />
          <Text fw={600} size="sm">
            Save Delivery ({characterName})
          </Text>
        </Group>
      }
      centered
    >
      <Stack gap="md">
        {result ? (
          <Alert color="teal" variant="light" icon={<CheckCircle2 size={16} />} title="Saved to deliverables/">
            <Stack gap={4}>
              <Text size="xs" className="break-all font-mono">
                {result.directory}
              </Text>
              <Group gap={6} mt={2}>
                <Badge size="xs" variant="outline" color="teal">
                  character.blend
                </Badge>
                <Badge size="xs" variant="outline" color="teal">
                  character.glb
                </Badge>
                <Badge size="xs" variant="outline" color="teal">
                  {Object.keys(result.renders).length} renders
                </Badge>
                {Object.keys(result.motions).length > 0 && (
                  <Badge size="xs" variant="outline" color="teal">
                    {Object.keys(result.motions).length} videos
                  </Badge>
                )}
              </Group>
            </Stack>
          </Alert>
        ) : (
          <>
            <Text size="xs" c="dimmed">
              Exports the currently saved recipe settings into <code>deliverables/&lt;delivery_id&gt;/</code> with{' '}
              <code>character.blend</code>, <code>character.glb</code>, and renders.
            </Text>

            <TextInput
              size="xs"
              label="Delivery ID"
              description="Alphanumeric, hyphens, underscores, or dots. Existing IDs cannot be overwritten."
              error={isDuplicate ? `Delivery ID "${trimmedId}" already exists. Choose a different name.` : undefined}
              disabled={deliver.isPending}
              value={deliveryId}
              onChange={(e) => setDeliveryId(e.currentTarget.value)}
            />

            <div>
              <Text size="xs" fw={500} mb={6}>
                Export Scope
              </Text>
              <SegmentedControl
                fullWidth
                size="xs"
                disabled={deliver.isPending}
                value={mode}
                data={[
                  { value: 'fast', label: 'Model & Stills (Fast)' },
                  { value: 'full', label: 'Full + Motion Videos' },
                ]}
                onChange={(val) => setMode(val as 'fast' | 'full')}
              />
              <Text size="11px" c="dimmed" mt={6}>
                {mode === 'fast'
                  ? 'Reuses the saved Studio build if available to save character.blend, character.glb, and PNG renders immediately.'
                  : 'Bakes and renders all configured motion clips to MP4 before packaging into deliverables/.'}
              </Text>
            </div>

            {deliver.error && (
              <Alert color="yellow" variant="light" p="xs">
                <Text size="xs">{deliver.error.message}</Text>
              </Alert>
            )}
          </>
        )}

        <Group justify="flex-end" gap="xs">
          {result ? (
            <Button size="xs" color="teal" onClick={onClose}>
              Done
            </Button>
          ) : (
            <>
              <Button size="xs" variant="subtle" color="gray" disabled={deliver.isPending} onClick={onClose}>
                Cancel
              </Button>
              <Button
                size="xs"
                color="violet"
                leftSection={<Package size={13} />}
                loading={deliver.isPending}
                disabled={!trimmedId || isDuplicate}
                onClick={() => deliver.mutate()}
              >
                {deliver.isPending ? `Saving… (${elapsedSec}s)` : 'Save to deliverables/'}
              </Button>
            </>
          )}
        </Group>
      </Stack>
    </Modal>
  );
}
