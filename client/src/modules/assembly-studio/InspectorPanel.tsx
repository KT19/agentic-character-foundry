import { useMemo, useState } from 'react';
import {
  Accordion,
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  ScrollArea,
  SegmentedControl,
  Switch,
  Tabs,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core';
import { Check, Eye, Play, RefreshCw, RotateCcw, Search, Wrench } from 'lucide-react';
import type { ComponentSettings, ComponentsMap, Motion, RenderEngineMode, StudioPreview } from '@/types/studio';
import { countModifiedBySection, diffComponentSettings, motionLabel } from '@/utils/studioSettings';
import { ComponentParameterRow } from './ComponentParameterRow';

interface InspectorPanelProps {
  components: ComponentsMap;
  saved: ComponentSettings;
  draft: ComponentSettings;
  motion: Motion;
  renderEngine: RenderEngineMode;
  current: StudioPreview | null;
  candidate: StudioPreview | null;
  isDirty: boolean;
  candidateMatches: boolean;
  pending: boolean;
  statusMessage: string;
  justSaved: boolean;
  error: Error | null;
  conflict: boolean;
  onEdit: (componentId: string, paramKey: string, value: number) => void;
  onResetParam: (componentId: string, paramKey: string) => void;
  onResetAll: () => void;
  onFocusView: (view: string) => void;
  onChangeRenderEngine: (engine: RenderEngineMode) => void;
  onBuildBaseline: () => void;
  onBuildPreview: () => void;
  onApply: () => void;
  onReload: () => void;
}

export function InspectorPanel({
  components,
  saved,
  draft,
  motion,
  renderEngine,
  current,
  candidate,
  isDirty,
  candidateMatches,
  pending,
  statusMessage,
  justSaved,
  error,
  conflict,
  onEdit,
  onResetParam,
  onResetAll,
  onFocusView,
  onChangeRenderEngine,
  onBuildBaseline,
  onBuildPreview,
  onApply,
  onReload,
}: InspectorPanelProps) {
  const sections = useMemo(
    () => [...new Set(Object.values(components).map((c) => c.section))],
    [components],
  );
  const [section, setSection] = useState<string>(sections[0] ?? 'Outfit');
  const [query, setQuery] = useState('');
  const [modifiedOnly, setModifiedOnly] = useState(false);

  const sectionCounts = useMemo(
    () => countModifiedBySection(components, saved, draft),
    [components, saved, draft],
  );
  const totalChanges = useMemo(
    () => diffComponentSettings(components, saved, draft).length,
    [components, saved, draft],
  );

  const visibleComponents = useMemo(() => {
    const q = query.trim().toLowerCase();
    return Object.entries(components).filter(([componentId, def]) => {
      if (!q && !modifiedOnly && def.section !== section) return false;
      const paramEntries = Object.entries(def.parameters);
      const hasModified = paramEntries.some(([k]) => draft[componentId]?.[k] !== saved[componentId]?.[k]);
      if (modifiedOnly && !hasModified) return false;
      if (!q) return true;
      return (
        def.label.toLowerCase().includes(q) ||
        componentId.toLowerCase().includes(q) ||
        paramEntries.some(([, p]) => p.label.toLowerCase().includes(q))
      );
    });
  }, [components, section, query, modifiedOnly, draft, saved]);

  return (
    <aside className="flex h-full min-h-0 flex-col border-l border-zinc-800 bg-[#141419]">
      <div className="shrink-0 space-y-2.5 border-b border-zinc-800 p-3">
        <Group justify="space-between" align="center">
          <Group gap={6}>
            <Wrench size={14} className="text-violet-400" />
            <Text fw={600} size="sm" className="text-zinc-100">
              Inspector
            </Text>
            {totalChanges > 0 && (
              <Badge size="xs" color="violet" variant="filled">
                {totalChanges} edited
              </Badge>
            )}
          </Group>
          <Switch
            size="xs"
            label="Modified"
            checked={modifiedOnly}
            onChange={(e) => setModifiedOnly(e.currentTarget.checked)}
          />
        </Group>

        <TextInput
          size="xs"
          placeholder="Filter components or params…"
          leftSection={<Search size={13} />}
          value={query}
          onChange={(e) => setQuery(e.currentTarget.value)}
        />

        {!query && !modifiedOnly && (
          <Tabs value={section} onChange={(val) => val && setSection(val)} variant="pills" radius="sm">
            <Tabs.List className="flex-wrap gap-1">
              {sections.map((sec) => (
                <Tabs.Tab key={sec} value={sec} className="px-2 py-1 text-xs">
                  <span className="flex items-center gap-1">
                    {sec}
                    {(sectionCounts[sec] ?? 0) > 0 && (
                      <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-violet-500/30 px-1 text-[10px] text-violet-200">
                        {sectionCounts[sec]}
                      </span>
                    )}
                  </span>
                </Tabs.Tab>
              ))}
            </Tabs.List>
          </Tabs>
        )}
      </div>

      <ScrollArea className="min-h-0 flex-1 px-3 py-2">
        {visibleComponents.length === 0 ? (
          <Text size="xs" c="dimmed" ta="center" py="xl">
            {modifiedOnly ? 'No modified parameters yet.' : 'No matching parameters.'}
          </Text>
        ) : (
          <Accordion
            multiple
            defaultValue={visibleComponents.slice(0, 3).map(([id]) => id)}
            variant="separated"
            radius="md"
            styles={{
              item: { backgroundColor: '#1a1a22', borderColor: '#27272f', marginBottom: 8 },
              control: { padding: '8px 10px' },
              content: { padding: '4px 10px 10px' },
            }}
          >
            {visibleComponents.map(([componentId, def]) => {
              const changedCount = Object.keys(def.parameters).filter(
                (k) => draft[componentId]?.[k] !== saved[componentId]?.[k],
              ).length;
              return (
                <Accordion.Item key={componentId} value={componentId}>
                  <div className="flex items-center pr-2">
                    <Accordion.Control className="flex-1">
                      <Group gap={6} justify="space-between" wrap="nowrap">
                        <Text size="xs" fw={600} className="text-zinc-200">
                          {def.label}
                        </Text>
                        {changedCount > 0 && (
                          <Badge size="xs" color="violet" variant="light">
                            {changedCount}
                          </Badge>
                        )}
                      </Group>
                    </Accordion.Control>
                    {def.review_view && (
                      <Tooltip label={`Focus ${def.review_view}`} openDelay={250}>
                        <ActionIcon
                          size="xs"
                          variant="subtle"
                          color="gray"
                          aria-label={`Focus ${def.label} view`}
                          onClick={() => onFocusView(def.review_view!)}
                        >
                          <Eye size={13} />
                        </ActionIcon>
                      </Tooltip>
                    )}
                  </div>
                  <Accordion.Panel>
                    <div className="space-y-2">
                      {Object.entries(def.parameters).map(([paramKey, param]) => (
                        <ComponentParameterRow
                          key={paramKey}
                          parameter={param}
                          value={draft[componentId]?.[paramKey] ?? param.value}
                          disabled={pending}
                          onChange={(val) => onEdit(componentId, paramKey, val)}
                          onReset={() => onResetParam(componentId, paramKey)}
                        />
                      ))}
                    </div>
                  </Accordion.Panel>
                </Accordion.Item>
              );
            })}
          </Accordion>
        )}
      </ScrollArea>

      <div className="shrink-0 space-y-2 border-t border-zinc-800 bg-[#18181f] p-3">
        {error && (
          <Alert color="yellow" variant="light" p="xs" className="text-xs">
            <Text size="xs" className="whitespace-pre-line">
              {error.message}
            </Text>
            {conflict && (
              <Button size="xs" variant="light" color="yellow" mt={6} leftSection={<RefreshCw size={12} />} onClick={onReload}>
                Reload settings
              </Button>
            )}
          </Alert>
        )}

        {(statusMessage || (justSaved && !isDirty)) && (
          <Text size="xs" className={justSaved && !isDirty ? 'text-emerald-300' : 'text-zinc-400'}>
            {statusMessage || 'Settings saved to character recipe.'}
          </Text>
        )}

        <div className="grid gap-1.5">
          <Group justify="space-between" align="center" gap="xs">
            <Text size="11px" c="dimmed">
              Preview Render
            </Text>
            <SegmentedControl
              size="xs"
              disabled={pending}
              value={renderEngine}
              data={[
                { value: 'eevee', label: 'Fast (EEVEE)' },
                { value: 'cycles', label: 'Cycles' },
              ]}
              onChange={(val) => onChangeRenderEngine(val as RenderEngineMode)}
            />
          </Group>
          {!current && (
            <Button
              size="xs"
              variant="default"
              fullWidth
              loading={pending}
              onClick={onBuildBaseline}
            >
              Build Saved ({motionLabel(motion)})
            </Button>
          )}
          <Button
            size="xs"
            color="violet"
            fullWidth
            leftSection={<Play size={13} />}
            loading={pending}
            disabled={pending || conflict || !current || !isDirty || candidateMatches}
            onClick={onBuildPreview}
          >
            Build Preview
          </Button>
          <Group gap="xs" grow>
            <Button
              size="xs"
              color="teal"
              variant="light"
              leftSection={<Check size={13} />}
              disabled={pending || conflict || !isDirty || !candidateMatches || !candidate}
              onClick={onApply}
            >
              Apply
            </Button>
            <Button
              size="xs"
              variant="subtle"
              color="gray"
              leftSection={<RotateCcw size={13} />}
              disabled={pending || !isDirty}
              onClick={onResetAll}
            >
              Reset
            </Button>
          </Group>
        </div>
      </div>
    </aside>
  );
}
