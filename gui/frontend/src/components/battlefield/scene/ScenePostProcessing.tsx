import { Bloom, BrightnessContrast, EffectComposer, SMAA, Vignette } from '@react-three/postprocessing';

interface ScenePostProcessingProps {
  enabled?: boolean;
}

export default function ScenePostProcessing({ enabled = true }: ScenePostProcessingProps) {
  if (!enabled) return null;

  return (
    <EffectComposer multisampling={0}>
      <SMAA />
      <BrightnessContrast brightness={0.03} contrast={0.1} />
      <Bloom
        luminanceThreshold={0.82}
        luminanceSmoothing={0.35}
        intensity={0.28}
        mipmapBlur
      />
      <Vignette offset={0.22} darkness={0.32} />
    </EffectComposer>
  );
}
