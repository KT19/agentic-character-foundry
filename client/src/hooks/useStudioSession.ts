import { useCallback, useEffect, useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '@/store/queryKeys';
import type { ComponentSettings, Motion, RenderEngineMode, StudioPreview, StudioProfile } from '@/types/studio';
import { studioApi, StudioRequestError } from '@/utils/studioApi';
import { areSettingsEqual, extractSavedSettings } from '@/utils/studioSettings';

interface UseStudioSessionParams {
  profile: StudioProfile;
  motion: Motion;
  renderEngine: RenderEngineMode;
  reviewFrame: number | undefined;
  onSaved: (revision: string) => void;
  onSelectMotion: (motion: Motion) => void;
  onSelectView: (view: string) => void;
}

export function useStudioSession({
  profile,
  motion,
  renderEngine,
  reviewFrame,
  onSaved,
  onSelectMotion,
  onSelectView,
}: UseStudioSessionParams) {
  const queryClient = useQueryClient();
  const saved = useMemo(() => extractSavedSettings(profile), [profile]);
  const [draft, setDraft] = useState<ComponentSettings>(saved);
  const [localCandidates, setLocalCandidates] = useState<StudioPreview[]>([]);
  const [selectedCandidateId, setSelectedCandidateId] = useState<Partial<Record<Motion, string>>>({});
  const [elapsedSec, setElapsedSec] = useState(0);

  const allCandidates = useMemo(() => {
    const byId = new Map<string, StudioPreview>();
    for (const item of [...localCandidates, ...profile.recent_previews]) {
      if (!byId.has(item.build_id)) {
        byId.set(item.build_id, item);
      }
    }
    return [...byId.values()];
  }, [localCandidates, profile.recent_previews]);

  const motionCandidates = useMemo(
    () => allCandidates.filter((item) => item.motion === motion),
    [allCandidates, motion],
  );

  const current = profile.saved_previews[motion] ?? null;
  const candidate = useMemo(() => {
    const chosenId = selectedCandidateId[motion];
    if (chosenId) {
      const found = motionCandidates.find((item) => item.build_id === chosenId);
      if (found) return found;
    }
    return motionCandidates[0] ?? null;
  }, [motionCandidates, selectedCandidateId, motion]);

  const isDirty = useMemo(() => !areSettingsEqual(draft, saved), [draft, saved]);
  const candidateMatches = useMemo(
    () => candidate !== null && areSettingsEqual(draft, candidate.component_settings),
    [candidate, draft],
  );

  const baseline = useMutation({
    mutationFn: () => studioApi.preview(profile, {}, motion, undefined, renderEngine),
    onSuccess: (preview) =>
      queryClient.setQueryData<StudioProfile>(queryKeys.studioProfile(profile.id), (prev) => ({
        ...profile,
        ...prev,
        saved_previews: { ...prev?.saved_previews, [preview.motion]: preview },
      })),
  });

  const generate = useMutation({
    mutationFn: () => studioApi.preview(profile, draft, motion, reviewFrame ?? current?.frame, renderEngine),
    onSuccess: (preview) => {
      setLocalCandidates((prev) => [preview, ...prev.filter((p) => p.build_id !== preview.build_id)]);
      setSelectedCandidateId((prev) => ({ ...prev, [preview.motion]: preview.build_id }));
    },
  });

  const apply = useMutation({
    mutationFn: (buildId: string) => studioApi.apply(profile.id, buildId),
    onSuccess: (next) => {
      onSaved(next.revision);
      queryClient.setQueryData(queryKeys.studioProfile(profile.id), next);
      setLocalCandidates([]);
      setSelectedCandidateId({});
    },
  });

  const reload = useMutation({
    mutationFn: () => studioApi.profile(profile.id),
    onSuccess: (next) => queryClient.setQueryData(queryKeys.studioProfile(profile.id), next),
  });

  const isBuilding = baseline.isPending || generate.isPending;
  const pending = isBuilding || apply.isPending || reload.isPending;
  const error = apply.error ?? generate.error ?? baseline.error ?? reload.error;
  const conflict = error instanceof StudioRequestError && error.status === 409;

  useEffect(() => {
    if (!isBuilding) {
      setElapsedSec(0);
      return;
    }
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 500);
    return () => window.clearInterval(timer);
  }, [isBuilding]);

  const clearErrors = useCallback(() => {
    baseline.reset();
    generate.reset();
    apply.reset();
    reload.reset();
  }, [baseline, generate, apply, reload]);

  const editParameter = useCallback(
    (componentId: string, paramKey: string, value: number) => {
      setDraft((prev) => ({
        ...prev,
        [componentId]: { ...prev[componentId], [paramKey]: value },
      }));
      const reviewView = profile.components[componentId]?.review_view;
      if (reviewView) {
        const matchedMotion = profile.motions.find((clip) => clip === reviewView);
        if (matchedMotion) {
          onSelectMotion(matchedMotion);
          onSelectView('frame');
        }
      }
    },
    [profile.components, profile.motions, onSelectMotion, onSelectView],
  );

  const resetParameter = useCallback(
    (componentId: string, paramKey: string) => {
      const value = saved[componentId]?.[paramKey];
      if (value !== undefined) {
        setDraft((prev) => ({
          ...prev,
          [componentId]: { ...prev[componentId], [paramKey]: value },
        }));
      }
    },
    [saved],
  );

  const resetAll = useCallback(() => {
    setDraft(saved);
  }, [saved]);

  const selectHistoryCandidate = useCallback((preview: StudioPreview) => {
    setSelectedCandidateId((prev) => ({ ...prev, [preview.motion]: preview.build_id }));
    setDraft(preview.component_settings);
    onSelectMotion(preview.motion);
  }, [onSelectMotion]);

  return {
    saved,
    draft,
    current,
    candidate,
    motionCandidates,
    isDirty,
    candidateMatches,
    pending,
    isBuilding,
    elapsedSec,
    error,
    conflict,
    statusMessage: isBuilding
      ? `Building & inspecting ${motion}… (${elapsedSec}s)`
      : apply.isPending
        ? 'Saving settings to recipe.json…'
        : reload.isPending
          ? 'Reloading character settings…'
          : candidate && isDirty && !candidateMatches
            ? 'Parameters edited — build a new preview to compare.'
            : '',
    editParameter,
    resetParameter,
    resetAll,
    selectHistoryCandidate,
    buildBaseline: () => {
      clearErrors();
      baseline.mutate();
    },
    buildPreview: () => {
      clearErrors();
      generate.mutate();
    },
    applyCandidate: () => {
      if (!candidate) return;
      clearErrors();
      apply.mutate(candidate.build_id);
    },
    reloadProfile: () => {
      clearErrors();
      reload.mutate();
    },
  };
}
