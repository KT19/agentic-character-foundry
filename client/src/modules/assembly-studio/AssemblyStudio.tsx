import { useState } from 'react';
import { Loader, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useStudioSession } from '@/hooks/useStudioSession';
import { queryKeys } from '@/store/queryKeys';
import { useStudioStore } from '@/store/useStudioStore';
import type { Motion, StudioCharacter, StudioProfile } from '@/types/studio';
import { studioApi } from '@/utils/studioApi';
import { DeliverModal } from './DeliverModal';
import { InspectorPanel } from './InspectorPanel';
import { PreviewStage } from './PreviewStage';
import { ReferenceLoupePanel } from './ReferenceLoupePanel';
import { StudioHeader } from './StudioHeader';

interface StudioWorkspaceProps {
  characters: StudioCharacter[];
  profile: StudioProfile;
  justSaved: boolean;
  onSelectCharacter: (id: string) => void;
  onSaved: (revision: string) => void;
}

function StudioWorkspace({
  characters,
  profile,
  justSaved,
  onSelectCharacter,
  onSaved,
}: StudioWorkspaceProps) {
  const motion = useStudioStore((s) => s.motion);
  const setMotion = useStudioStore((s) => s.setMotion);
  const setActiveView = useStudioStore((s) => s.setActiveView);
  const showReference = useStudioStore((s) => s.showReference);
  const toggleReference = useStudioStore((s) => s.toggleReference);
  const renderEngine = useStudioStore((s) => s.renderEngine);
  const setRenderEngine = useStudioStore((s) => s.setRenderEngine);
  const [reviewFrames, setReviewFrames] = useState<Partial<Record<Motion, number>>>({});
  const [deliverOpen, setDeliverOpen] = useState(false);

  const effectiveMotion = profile.motions.includes(motion) ? motion : profile.motions[0];
  const hasReferences = profile.reference_images.length > 0;
  const referenceVisible = hasReferences && showReference;

  const session = useStudioSession({
    profile,
    motion: effectiveMotion,
    renderEngine,
    reviewFrame: reviewFrames[effectiveMotion],
    onSaved,
    onSelectMotion: setMotion,
    onSelectView: setActiveView,
  });

  const handleFocusView = (reviewView: string) => {
    const matchedMotion = profile.motions.find((clip) => clip === reviewView);
    if (matchedMotion) {
      setMotion(matchedMotion);
      setActiveView('frame');
    } else {
      setActiveView(reviewView);
    }
  };

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[#111116] text-zinc-100">
      <StudioHeader
        characters={characters}
        selectedCharacterId={profile.id}
        motions={profile.motions}
        motion={effectiveMotion}
        history={session.motionCandidates}
        selectedCandidateId={session.candidate?.build_id ?? null}
        hasReferences={hasReferences}
        showReference={showReference}
        isDirty={session.isDirty}
        disabled={session.pending}
        onSelectCharacter={onSelectCharacter}
        onSelectMotion={(next) => {
          setMotion(next);
          setActiveView('frame');
        }}
        onSelectHistory={session.selectHistoryCandidate}
        onToggleReference={toggleReference}
        onOpenDeliver={() => setDeliverOpen(true)}
      />

      <main
        className={`grid min-h-0 flex-1 grid-cols-1 ${
          referenceVisible
            ? 'lg:grid-cols-[300px_minmax(0,1fr)_360px]'
            : 'lg:grid-cols-[minmax(0,1fr)_360px]'
        }`}
      >
        {referenceVisible && (
          <ReferenceLoupePanel images={profile.reference_images} onClose={toggleReference} />
        )}

        <PreviewStage
          key={`${profile.id}:${effectiveMotion}:${session.current?.build_id ?? 'none'}:${session.candidate?.build_id ?? 'none'}`}
          characterId={profile.id}
          current={session.current}
          candidate={session.candidate}
          components={profile.components}
          motion={effectiveMotion}
          frame={reviewFrames[effectiveMotion]}
          onFrameChange={(f) => setReviewFrames((prev) => ({ ...prev, [effectiveMotion]: f }))}
        />

        <InspectorPanel
          components={profile.components}
          saved={session.saved}
          draft={session.draft}
          motion={effectiveMotion}
          renderEngine={renderEngine}
          current={session.current}
          candidate={session.candidate}
          isDirty={session.isDirty}
          candidateMatches={session.candidateMatches}
          pending={session.pending}
          statusMessage={session.statusMessage}
          justSaved={justSaved}
          error={session.error}
          conflict={session.conflict}
          onEdit={session.editParameter}
          onResetParam={session.resetParameter}
          onResetAll={session.resetAll}
          onFocusView={handleFocusView}
          onChangeRenderEngine={setRenderEngine}
          onBuildBaseline={session.buildBaseline}
          onBuildPreview={session.buildPreview}
          onApply={session.applyCandidate}
          onReload={session.reloadProfile}
        />
      </main>

      <DeliverModal
        opened={deliverOpen}
        characterId={profile.id}
        characterName={profile.name}
        existingDeliveries={profile.existing_deliveries}
        onClose={() => setDeliverOpen(false)}
      />
    </div>
  );
}

export function AssemblyStudio() {
  const selectedCharacterId = useStudioStore((s) => s.selectedCharacterId);
  const setSelectedCharacterId = useStudioStore((s) => s.setSelectedCharacterId);
  const [savedRevision, setSavedRevision] = useState<string | null>(null);

  const characters = useQuery({
    queryKey: queryKeys.studioCharacters,
    queryFn: studioApi.list,
  });

  const activeId = selectedCharacterId ?? characters.data?.[0]?.id ?? '';
  const profile = useQuery({
    queryKey: queryKeys.studioProfile(activeId),
    queryFn: () => studioApi.profile(activeId),
    enabled: Boolean(activeId),
    refetchOnWindowFocus: false,
  });

  if (profile.data) {
    return (
      <StudioWorkspace
        key={`${profile.data.id}:${profile.data.revision}`}
        characters={characters.data ?? []}
        profile={profile.data}
        justSaved={savedRevision === profile.data.revision}
        onSelectCharacter={setSelectedCharacterId}
        onSaved={setSavedRevision}
      />
    );
  }

  const error = characters.error ?? profile.error;
  return (
    <div className="grid h-screen place-items-center bg-[#111116] text-zinc-200">
      {error ? (
        <Text size="sm" c="yellow">
          {error.message}
        </Text>
      ) : characters.data?.length === 0 ? (
        <Text size="sm" c="dimmed">
          No characters have editable components.
        </Text>
      ) : (
        <div className="flex items-center gap-3">
          <Loader size="sm" color="violet" />
          <Text size="sm" c="dimmed">
            Loading Character Studio…
          </Text>
        </div>
      )}
    </div>
  );
}
