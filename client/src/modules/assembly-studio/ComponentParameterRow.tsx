import { ActionIcon, NumberInput, Slider, Text, Tooltip } from '@mantine/core';
import { RotateCcw } from 'lucide-react';
import type { ParameterDefinition } from '@/types/studio';
import { formatStepValue } from '@/utils/studioSettings';

interface ComponentParameterRowProps {
  parameter: ParameterDefinition;
  value: number;
  disabled: boolean;
  onChange: (value: number) => void;
  onReset: () => void;
}

export function ComponentParameterRow({
  parameter,
  value,
  disabled,
  onChange,
  onReset,
}: ComponentParameterRowProps) {
  const isModified = value !== parameter.value;
  const delta = formatStepValue(value - parameter.value, parameter.step);
  const deltaLabel = delta > 0 ? `+${delta}` : `${delta}`;

  const handleNumberChange = (next: string | number) => {
    if (typeof next !== 'number' || Number.isNaN(next)) return;
    const clamped = Math.max(parameter.minimum, Math.min(parameter.maximum, next));
    onChange(formatStepValue(clamped, parameter.step));
  };

  return (
    <div
      className={`rounded-md border px-2.5 py-2 transition-colors ${
        isModified
          ? 'border-violet-500/40 bg-violet-500/5'
          : 'border-zinc-800/80 bg-zinc-900/40'
      }`}
    >
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="min-w-0">
          <Text size="xs" fw={500} className="truncate text-zinc-200">
            {parameter.label}
          </Text>
          <Text size="10px" className="tabular-nums text-zinc-500">
            Saved: {parameter.value} {parameter.unit}
            {isModified && (
              <span className="ml-1.5 font-medium text-violet-300">({deltaLabel})</span>
            )}
          </Text>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <NumberInput
            size="xs"
            w={82}
            aria-label={parameter.label}
            disabled={disabled}
            min={parameter.minimum}
            max={parameter.maximum}
            step={parameter.step}
            value={value}
            suffix={` ${parameter.unit}`}
            hideControls={false}
            onChange={handleNumberChange}
            styles={{ input: { textAlign: 'right', fontVariantNumeric: 'tabular-nums', paddingRight: 22 } }}
          />
          <Tooltip label={`Reset to ${parameter.value} ${parameter.unit}`} openDelay={300}>
            <ActionIcon
              size="xs"
              variant="subtle"
              color="gray"
              aria-label={`Reset ${parameter.label}`}
              disabled={disabled || !isModified}
              onClick={onReset}
            >
              <RotateCcw size={12} />
            </ActionIcon>
          </Tooltip>
        </div>
      </div>

      <Slider
        size="xs"
        color="violet"
        disabled={disabled}
        min={parameter.minimum}
        max={parameter.maximum}
        step={parameter.step}
        value={value}
        label={(v) => `${v} ${parameter.unit}`}
        onChange={(v) => onChange(formatStepValue(v, parameter.step))}
      />
    </div>
  );
}
