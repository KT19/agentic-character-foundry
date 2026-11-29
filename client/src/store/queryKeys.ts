import type { Motion } from '@/types/studio';

export const queryKeys = {
  studioCharacters: ['studio', 'characters'] as const,
  studioProfile: (characterId: string) => ['studio', 'profile', characterId] as const,
  studioFrame: (buildId: string | undefined, frame: number) =>
    ['studio', 'frame', buildId ?? 'none', frame] as const,
  studioReport: (reportUrl: string | null) => ['studio', 'report', reportUrl ?? 'none'] as const,
  studioMotionMedia: (buildId: string, motion: Motion) =>
    ['studio', 'motion-media', buildId, motion] as const,
};
