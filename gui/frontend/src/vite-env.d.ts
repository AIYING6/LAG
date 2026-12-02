/// <reference types="vite/client" />

// 兜底声明：@types/js-yaml 已安装，此声明防止 bundler moduleResolution 下偶发的类型解析失败
declare module 'js-yaml' {
  export function load(str: string, opts?: any): any
  export function dump(obj: any, opts?: any): string
}

// @react-three/postprocessing 没有独立 @types 包，补充最小声明
declare module '@react-three/postprocessing' {
  import type { ReactNode } from 'react'
  export function EffectComposer(props: { children?: ReactNode; [k: string]: any }): JSX.Element
  export function Bloom(props: {
    luminanceThreshold?: number; luminanceSmoothing?: number;
    intensity?: number; mipmapBlur?: boolean; [k: string]: any;
  }): JSX.Element
  export function SMAA(props: { [k: string]: any }): JSX.Element
  export function BrightnessContrast(props: {
    brightness?: number; contrast?: number; [k: string]: any;
  }): JSX.Element
  export function Vignette(props: {
    offset?: number; darkness?: number; [k: string]: any;
  }): JSX.Element
}
