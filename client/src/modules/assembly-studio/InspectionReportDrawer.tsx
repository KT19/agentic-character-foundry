import { Badge, Button, Drawer, Group, Loader, ScrollArea, Stack, Table, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { queryKeys } from '@/store/queryKeys';
import { studioApi } from '@/utils/studioApi';

interface InspectionReportDrawerProps {
  opened: boolean;
  title: string;
  reportUrl: string | null;
  onClose: () => void;
  onSeekFrame?: (frame: number) => void;
}

export function InspectionReportDrawer({
  opened,
  title,
  reportUrl,
  onClose,
  onSeekFrame,
}: InspectionReportDrawerProps) {
  const report = useQuery({
    queryKey: queryKeys.studioReport(reportUrl),
    queryFn: () => studioApi.report(reportUrl!),
    enabled: opened && Boolean(reportUrl),
    staleTime: Infinity,
  });

  const firstFrame = report.data?.preview_frame_range?.[0] ?? 1;
  const toRelativeFrame = (rawFrame: number) => Math.max(1, rawFrame - firstFrame + 1);

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size="lg"
      title={
        <Group gap="xs">
          <Text fw={600} size="sm">
            Inspection Report
          </Text>
          <Badge size="xs" variant="light" color="violet">
            {title}
          </Badge>
        </Group>
      }
    >
      {report.isLoading ? (
        <Group justify="center" py="xl">
          <Loader size="sm" color="violet" />
        </Group>
      ) : report.error ? (
        <Text size="xs" c="yellow">
          {report.error.message}
        </Text>
      ) : report.data ? (
        <ScrollArea h="calc(100vh - 90px)">
          <Stack gap="md">
            <Group justify="space-between">
              <Text size="xs" c="dimmed">
                Frames checked: {report.data.frames_checked?.length ?? 0} ({report.data.fps ?? 24} fps)
              </Text>
              {reportUrl && (
                <Button component="a" href={reportUrl} target="_blank" rel="noreferrer" size="xs" variant="subtle">
                  Raw JSON
                </Button>
              )}
            </Group>

            {report.data.contacts && Object.keys(report.data.contacts).length > 0 && (
              <div>
                <Text fw={600} size="xs" mb={6} className="text-zinc-300">
                  Contacts
                </Text>
                <Table fz="xs" highlightOnHover withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Target</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Frames</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {Object.entries(report.data.contacts).map(([name, item]) => (
                      <Table.Tr key={name}>
                        <Table.Td className="font-mono text-[11px]">{name}</Table.Td>
                        <Table.Td>
                          <Badge size="xs" color={item.status === 'clear' ? 'teal' : 'yellow'} variant="light">
                            {item.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Group gap={4}>
                            {(item.intersection_frames ?? []).slice(0, 6).map((f) => {
                              const rel = toRelativeFrame(f);
                              return onSeekFrame ? (
                                <Button
                                  key={f}
                                  size="compact-xs"
                                  variant="light"
                                  color="yellow"
                                  onClick={() => {
                                    onSeekFrame(rel);
                                    onClose();
                                  }}
                                >
                                  F{rel}
                                </Button>
                              ) : (
                                <Badge key={f} size="xs" variant="outline">
                                  F{rel}
                                </Badge>
                              );
                            })}
                          </Group>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </div>
            )}

            {report.data.surface_quality && Object.keys(report.data.surface_quality).length > 0 && (
              <div>
                <Text fw={600} size="xs" mb={6} className="text-zinc-300">
                  Surface Quality
                </Text>
                <Table fz="xs" highlightOnHover withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Mesh</Table.Th>
                      <Table.Th>Self-Intersections</Table.Th>
                      <Table.Th>Max Disp.</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {Object.entries(report.data.surface_quality).map(([name, item]) => {
                      const frames = item.self_intersection_frames ?? [];
                      return (
                        <Table.Tr key={name}>
                          <Table.Td className="font-mono text-[11px]">{name}</Table.Td>
                          <Table.Td>
                            {frames.length === 0 ? (
                              <Badge size="xs" color="teal" variant="light">
                                0
                              </Badge>
                            ) : (
                              <Group gap={4}>
                                {frames.slice(0, 5).map((f) => {
                                  const rel = toRelativeFrame(f);
                                  return (
                                    <Button
                                      key={f}
                                      size="compact-xs"
                                      variant="light"
                                      color="yellow"
                                      onClick={() => {
                                        onSeekFrame?.(rel);
                                        onClose();
                                      }}
                                    >
                                      F{rel}
                                    </Button>
                                  );
                                })}
                              </Group>
                            )}
                          </Table.Td>
                          <Table.Td className="tabular-nums">
                            {item.max_displacement_m !== undefined
                              ? `${(item.max_displacement_m * 1000).toFixed(1)} mm`
                              : '—'}
                          </Table.Td>
                        </Table.Tr>
                      );
                    })}
                  </Table.Tbody>
                </Table>
              </div>
            )}

            {report.data.grips && Object.keys(report.data.grips).length > 0 && (
              <div>
                <Text fw={600} size="xs" mb={6} className="text-zinc-300">
                  Grips
                </Text>
                <Table fz="xs" highlightOnHover withTableBorder>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Grip</Table.Th>
                      <Table.Th>Status</Table.Th>
                      <Table.Th>Failed Frames</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {Object.entries(report.data.grips).map(([name, item]) => (
                      <Table.Tr key={name}>
                        <Table.Td className="font-mono text-[11px]">{name}</Table.Td>
                        <Table.Td>
                          <Badge size="xs" color={item.status === 'held' ? 'teal' : 'yellow'} variant="light">
                            {item.status}
                          </Badge>
                        </Table.Td>
                        <Table.Td>{item.failed_frames?.length ?? 0}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </div>
            )}
          </Stack>
        </ScrollArea>
      ) : null}
    </Drawer>
  );
}
