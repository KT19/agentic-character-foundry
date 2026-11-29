import { create } from 'zustand';
import type { CameraPreset, CompareMode, Motion, RenderEngineMode } from '@/types/studio';

export interface CameraPose {
  position: [number, number, number];
  target: [number, number, number];
  sourceId: string;
}

interface StudioUiState {
  selectedCharacterId: string | null;
  motion: Motion;
  activeView: string;
  compareMode: CompareMode;
  wipePercent: number;
  imageZoom: number;
  imagePan: { x: number; y: number };
  wireframe: boolean;
  showReference: boolean;
  renderEngine: RenderEngineMode;
  cameraPreset: CameraPreset;
  cameraPresetNonce: number;
  syncedCamera: CameraPose | null;
  setSelectedCharacterId: (id: string) => void;
  setMotion: (motion: Motion) => void;
  setActiveView: (view: string) => void;
  setCompareMode: (mode: CompareMode) => void;
  setWipePercent: (value: number) => void;
  setImageZoom: (zoom: number) => void;
  setImagePan: (pan: { x: number; y: number }) => void;
  resetImageTransform: () => void;
  setWireframe: (enabled: boolean) => void;
  toggleReference: () => void;
  setRenderEngine: (engine: RenderEngineMode) => void;
  triggerCameraPreset: (preset: CameraPreset) => void;
  setSyncedCamera: (pose: CameraPose) => void;
}

export const useStudioStore = create<StudioUiState>((set) => ({
  selectedCharacterId: null,
  motion: 'idle',
  activeView: 'frame',
  compareMode: 'side-by-side',
  wipePercent: 50,
  imageZoom: 1,
  imagePan: { x: 0, y: 0 },
  wireframe: false,
  showReference: false,
  renderEngine: 'eevee',
  cameraPreset: 'three_quarter',
  cameraPresetNonce: 0,
  syncedCamera: null,
  setSelectedCharacterId: (id) => set({ selectedCharacterId: id }),
  setMotion: (motion) => set({ motion }),
  setActiveView: (activeView) => set({ activeView }),
  setCompareMode: (compareMode) => set({ compareMode }),
  setWipePercent: (wipePercent) => set({ wipePercent: Math.max(0, Math.min(100, wipePercent)) }),
  setImageZoom: (imageZoom) => set({ imageZoom: Math.max(1, Math.min(5, imageZoom)) }),
  setImagePan: (imagePan) => set({ imagePan }),
  resetImageTransform: () => set({ imageZoom: 1, imagePan: { x: 0, y: 0 } }),
  setWireframe: (wireframe) => set({ wireframe }),
  toggleReference: () => set((state) => ({ showReference: !state.showReference })),
  setRenderEngine: (renderEngine) => set({ renderEngine }),
  triggerCameraPreset: (cameraPreset) =>
    set((state) => ({ cameraPreset, cameraPresetNonce: state.cameraPresetNonce + 1, syncedCamera: null })),
  setSyncedCamera: (syncedCamera) => set({ syncedCamera }),
}));
