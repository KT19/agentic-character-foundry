import type {
  ComponentSettings,
  InspectionReportPayload,
  Motion,
  RenderEngineMode,
  StudioCharacter,
  StudioDeliveryResult,
  StudioPreview,
  StudioProfile,
} from '@/types/studio';

const CHARACTERS_URL = '/api/v1/studio/characters';

export class StudioRequestError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = 'StudioRequestError';
  }
}

async function requestJson<T>(url: string, body?: object): Promise<T> {
  const response = await fetch(
    url,
    body === undefined
      ? undefined
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        },
  );
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: unknown };
    const message =
      typeof payload.detail === 'string'
        ? payload.detail
        : `Studio request failed (HTTP ${response.status}).`;
    throw new StudioRequestError(response.status, message);
  }
  return response.json() as Promise<T>;
}

export const studioApi = {
  list: () => requestJson<StudioCharacter[]>(CHARACTERS_URL),
  profile: (characterId: string) =>
    requestJson<StudioProfile>(`${CHARACTERS_URL}/${encodeURIComponent(characterId)}`),
  preview: (
    profile: StudioProfile,
    settings: ComponentSettings,
    motion: Motion,
    frame?: number,
    renderEngine: RenderEngineMode = 'eevee',
  ) =>
    requestJson<StudioPreview>(`${CHARACTERS_URL}/${encodeURIComponent(profile.id)}/preview`, {
      revision: profile.revision,
      component_settings: settings,
      motion,
      frame,
      render_engine: renderEngine,
    }),
  media: (characterId: string, buildId: string, frame?: number) =>
    requestJson<{ url: string }>(
      `${CHARACTERS_URL}/${encodeURIComponent(characterId)}/previews/${encodeURIComponent(buildId)}/media${
        frame === undefined ? '' : `?frame=${frame}`
      }`,
      {},
    ),
  apply: (characterId: string, buildId: string) =>
    requestJson<StudioProfile>(`${CHARACTERS_URL}/${encodeURIComponent(characterId)}/apply`, {
      build_id: buildId,
    }),
  deliver: (characterId: string, deliveryId: string, includeMotions: boolean) =>
    requestJson<StudioDeliveryResult>(`${CHARACTERS_URL}/${encodeURIComponent(characterId)}/deliver`, {
      delivery_id: deliveryId,
      include_motions: includeMotions,
    }),
  report: (reportUrl: string) => requestJson<InspectionReportPayload>(reportUrl),
};
