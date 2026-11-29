import type { ComponentSettings, ComponentsMap, Motion, ParameterDiff, StudioProfile } from '@/types/studio';

export function motionLabel(motion: Motion): string {
  return motion
    .split('_')
    .filter(Boolean)
    .map((part) => part[0].toUpperCase() + part.slice(1))
    .join(' ');
}

export function extractSavedSettings(profile: StudioProfile): ComponentSettings {
  return Object.fromEntries(
    Object.entries(profile.components).map(([componentId, component]) => [
      componentId,
      Object.fromEntries(
        Object.entries(component.parameters).map(([paramKey, param]) => [paramKey, param.value]),
      ),
    ]),
  );
}

export function areSettingsEqual(a: ComponentSettings, b: ComponentSettings): boolean {
  return Object.entries(a).every(([componentId, params]) =>
    Object.entries(params).every(([paramKey, value]) => value === b[componentId]?.[paramKey]),
  );
}

export function diffComponentSettings(
  components: ComponentsMap,
  baseline: ComponentSettings,
  target: ComponentSettings | undefined,
): ParameterDiff[] {
  if (!target) return [];
  const diffs: ParameterDiff[] = [];
  for (const [componentId, definition] of Object.entries(components)) {
    for (const [parameterKey, param] of Object.entries(definition.parameters)) {
      const saved = baseline[componentId]?.[parameterKey] ?? param.value;
      const value = target[componentId]?.[parameterKey];
      if (value !== undefined && value !== saved) {
        diffs.push({
          id: `${componentId}.${parameterKey}`,
          componentId,
          componentLabel: definition.label,
          parameterKey,
          label: param.label,
          unit: param.unit,
          saved,
          value,
          reviewView: definition.review_view,
        });
      }
    }
  }
  return diffs;
}

export function countModifiedBySection(
  components: ComponentsMap,
  saved: ComponentSettings,
  draft: ComponentSettings,
): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const [componentId, definition] of Object.entries(components)) {
    let changed = 0;
    for (const paramKey of Object.keys(definition.parameters)) {
      if (draft[componentId]?.[paramKey] !== saved[componentId]?.[paramKey]) {
        changed += 1;
      }
    }
    counts[definition.section] = (counts[definition.section] ?? 0) + changed;
  }
  return counts;
}

export function formatStepValue(value: number, step: number): number {
  const decimals = step.toString().includes('.') ? step.toString().split('.')[1].length : 0;
  return Number(value.toFixed(Math.min(decimals, 4)));
}
