export type ComponentSettings = Record<string, Record<string, number>>;
export type Motion = string;
export type CompareMode = 'side-by-side' | 'wipe' | 'toggle';
export type CameraPreset = 'front' | 'three_quarter' | 'side' | 'back' | 'bust';
export type RenderEngineMode = 'eevee' | 'cycles';

export interface ParameterDefinition {
  label: string;
  unit: string;
  minimum: number;
  maximum: number;
  step: number;
  value: number;
}

export interface EditableComponentDefinition {
  label: string;
  section: string;
  review_view: string | null;
  parameters: Record<string, ParameterDefinition>;
}

export type ComponentsMap = Record<string, EditableComponentDefinition>;

export interface StudioCharacter {
  id: string;
  name: string;
}

export interface StudioCheckIssue {
  name: string;
  status: string;
  frames: number[];
}

export interface StudioClipReview {
  frames: number;
  fps: number;
  report_url: string;
  issues: StudioCheckIssue[];
}

export interface StudioPreview {
  build_id: string;
  character_id: string;
  source_revision: string;
  result_revision: string;
  created_at: string | null;
  component_settings: ComponentSettings;
  stills: Record<string, string>;
  model_url: string;
  motion: Motion;
  frame: number;
  frame_url: string;
  jump_apex_cm: number | null;
  jump_apex_frame: number | null;
  reviews: Partial<Record<Motion, StudioClipReview>>;
}

export interface StudioReferenceImage {
  name: string;
  url: string;
}

export interface StudioDeliveryResult {
  delivery_id: string;
  directory: string;
  glb_path: string;
  blend_path: string;
  renders: Record<string, string>;
  motions: Record<string, string>;
}

export interface StudioProfile extends StudioCharacter {
  revision: string;
  components: ComponentsMap;
  motions: Motion[];
  saved_previews: Partial<Record<Motion, StudioPreview>>;
  recent_previews: StudioPreview[];
  reference_images: StudioReferenceImage[];
  existing_deliveries: string[];
}

export interface ParameterDiff {
  id: string;
  componentId: string;
  componentLabel: string;
  parameterKey: string;
  label: string;
  unit: string;
  saved: number;
  value: number;
  reviewView: string | null;
}

export interface InspectionContactEntry {
  status: string;
  intersection_frames?: number[];
  max_penetration_m?: number;
  min_clearance_m?: number;
}

export interface InspectionSurfaceEntry {
  self_intersection_frames?: number[];
  max_displacement_m?: number;
}

export interface InspectionGripEntry {
  status: string;
  failed_frames?: number[];
  largest_open_arc_deg?: number;
}

export interface InspectionReportPayload {
  motion?: string;
  fps?: number;
  preview_frame_range?: [number, number];
  frames_checked?: number[];
  contacts?: Record<string, InspectionContactEntry>;
  surface_quality?: Record<string, InspectionSurfaceEntry>;
  grips?: Record<string, InspectionGripEntry>;
}
