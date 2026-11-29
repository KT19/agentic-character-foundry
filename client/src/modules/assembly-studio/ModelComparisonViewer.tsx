import { Suspense, useEffect, useMemo, useRef } from 'react';
import { Badge, Button, Group, Switch, Text } from '@mantine/core';
import { Canvas, useThree } from '@react-three/fiber';
import { Bounds, OrbitControls, useGLTF } from '@react-three/drei';
import type { OrbitControls as OrbitControlsImpl } from 'three-stdlib';
import * as THREE from 'three';
import { clone } from 'three/examples/jsm/utils/SkeletonUtils.js';
import { useStudioStore } from '@/store/useStudioStore';
import type { CameraPreset, StudioPreview } from '@/types/studio';
import { InspectionSummaryBar } from './InspectionSummaryBar';

const PRESET_VECTORS: Record<CameraPreset, { pos: [number, number, number]; target: [number, number, number] }> = {
  front: { pos: [0, 0.95, 2.7], target: [0, 0.85, 0] },
  three_quarter: { pos: [-1.7, 1.05, 2.2], target: [0, 0.85, 0] },
  side: { pos: [-2.7, 0.95, 0], target: [0, 0.85, 0] },
  back: { pos: [0, 0.95, -2.7], target: [0, 0.85, 0] },
  bust: { pos: [0, 1.35, 1.05], target: [0, 1.32, 0] },
};

function CharacterMesh({ url, wireframe }: { url: string; wireframe: boolean }) {
  const { scene } = useGLTF(url);
  const model = useMemo(() => clone(scene), [scene]);

  useEffect(() => {
    model.traverse((obj) => {
      if (obj instanceof THREE.Mesh) {
        const materials = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const mat of materials) {
          if (mat && 'wireframe' in mat) {
            (mat as THREE.MeshStandardMaterial).wireframe = wireframe;
          }
        }
      }
    });
  }, [model, wireframe]);

  return <primitive object={model} />;
}

function SyncedOrbitRig({ paneId }: { paneId: string }) {
  const controlsRef = useRef<OrbitControlsImpl | null>(null);
  const { camera } = useThree();
  const syncedCamera = useStudioStore((s) => s.syncedCamera);
  const setSyncedCamera = useStudioStore((s) => s.setSyncedCamera);
  const cameraPreset = useStudioStore((s) => s.cameraPreset);
  const cameraPresetNonce = useStudioStore((s) => s.cameraPresetNonce);
  const applyingRef = useRef(false);

  useEffect(() => {
    if (cameraPresetNonce === 0 || !controlsRef.current) return;
    const preset = PRESET_VECTORS[cameraPreset];
    applyingRef.current = true;
    camera.position.set(...preset.pos);
    controlsRef.current.target.set(...preset.target);
    controlsRef.current.update();
    applyingRef.current = false;
  }, [camera, cameraPreset, cameraPresetNonce]);

  useEffect(() => {
    if (!syncedCamera || syncedCamera.sourceId === paneId || !controlsRef.current) return;
    applyingRef.current = true;
    camera.position.set(...syncedCamera.position);
    controlsRef.current.target.set(...syncedCamera.target);
    controlsRef.current.update();
    applyingRef.current = false;
  }, [camera, syncedCamera, paneId]);

  return (
    <OrbitControls
      ref={controlsRef}
      makeDefault
      onChange={() => {
        if (applyingRef.current || !controlsRef.current) return;
        const p = camera.position;
        const t = controlsRef.current.target;
        setSyncedCamera({
          position: [p.x, p.y, p.z],
          target: [t.x, t.y, t.z],
          sourceId: paneId,
        });
      }}
    />
  );
}

interface ModelComparisonViewerProps {
  builds: readonly [StudioPreview | null, StudioPreview | null];
  onOpenReport: (title: string, url: string) => void;
}

const SIDE_LABELS = ['Saved', 'Candidate'] as const;

export function ModelComparisonViewer({ builds, onOpenReport }: ModelComparisonViewerProps) {
  const wireframe = useStudioStore((s) => s.wireframe);
  const setWireframe = useStudioStore((s) => s.setWireframe);
  const triggerCameraPreset = useStudioStore((s) => s.triggerCameraPreset);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-zinc-800 bg-[#18181f] px-3 py-1.5">
        <Group gap={6}>
          <Text size="xs" c="dimmed">
            Camera (Synced):
          </Text>
          {(['front', 'three_quarter', 'side', 'back', 'bust'] as CameraPreset[]).map((preset) => (
            <Button
              key={preset}
              size="compact-xs"
              variant="default"
              onClick={() => triggerCameraPreset(preset)}
            >
              {preset === 'three_quarter' ? '3/4' : preset[0].toUpperCase() + preset.slice(1)}
            </Button>
          ))}
        </Group>
        <Switch
          size="xs"
          label="Wireframe"
          checked={wireframe}
          onChange={(e) => setWireframe(e.currentTarget.checked)}
        />
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-px bg-zinc-800 md:grid-cols-2">
        {builds.map((preview, idx) => (
          <div key={SIDE_LABELS[idx]} className="flex min-h-0 flex-col bg-[#16161d]">
            <Group justify="space-between" className="shrink-0 border-b border-zinc-800/80 px-3 py-1.5">
              <Badge size="xs" color={idx === 0 ? 'gray' : 'violet'} variant="light">
                {SIDE_LABELS[idx]}
              </Badge>
              {preview && (
                <Text size="11px" c="dimmed" className="font-mono">
                  {preview.build_id}
                </Text>
              )}
            </Group>
            <div className="relative min-h-0 flex-1 bg-[#1e1e26]">
              {preview ? (
                <Canvas camera={{ position: [-1.7, 1.05, 2.2], fov: 35 }}>
                  <color attach="background" args={['#1e1e26']} />
                  <hemisphereLight intensity={2.0} />
                  <directionalLight position={[-3, 4, 4]} intensity={2.2} />
                  <directionalLight position={[3, 2, -3]} intensity={0.8} />
                  <SyncedOrbitRig paneId={SIDE_LABELS[idx]} />
                  <Suspense fallback={null}>
                    <Bounds fit clip margin={1.2}>
                      <CharacterMesh url={preview.model_url} wireframe={wireframe} />
                    </Bounds>
                  </Suspense>
                </Canvas>
              ) : (
                <div className="grid h-full place-items-center px-6 text-center">
                  <Text size="xs" c="dimmed">
                    {idx === 0 ? 'Build the saved baseline first.' : 'Build a preview to inspect in 3D.'}
                  </Text>
                </div>
              )}
            </div>
            {preview && (
              <InspectionSummaryBar
                label={SIDE_LABELS[idx]}
                preview={preview}
                motion="idle"
                onOpenReport={onOpenReport}
              />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
