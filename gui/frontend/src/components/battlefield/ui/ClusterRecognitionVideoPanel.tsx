import { useEffect, useMemo, useRef, useState } from 'react';
import { X, Video } from 'lucide-react';

import type { RecognitionWindowInfo } from '@/types/clusterControl';

/** 集群探测识别窗口统一使用的演示视频（public/video，需 H.264） */
export const CLUSTER_RECOGNITION_VIDEO_SRC =
  '/video/ca6966c9d40abd7450a0d9bb34db05d8.mp4';

/** 换源后提高版本号，避免浏览器继续用旧缓存 */
const CLUSTER_RECOGNITION_VIDEO_VERSION = 'h264-boxed-ca6966-v2';

export type ClusterRecognitionVideoPanelProps = {
  windows: RecognitionWindowInfo[];
  onClose: (windowId: string) => void;
  /** 显示管理：隐藏 UI 但不卸载，便于再次打开 */
  visible?: boolean;
  /** 与顶部仿真暂停/继续联动 */
  paused?: boolean;
  /** 累计已识别目标数（与任务进度条的「识别 X/Y」同源） */
  recognized?: { identified: number; required?: number } | null;
};

function RecognitionVideoPlayer({ label, paused = false }: { label: string; paused?: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);
  const pausedRef = useRef(paused);
  const src = `${CLUSTER_RECOGNITION_VIDEO_SRC}?v=${CLUSTER_RECOGNITION_VIDEO_VERSION}`;

  pausedRef.current = paused;

  useEffect(() => {
    const el = videoRef.current;
    if (!el) return;

    let cancelled = false;
    setError(null);

    const tryPlay = async () => {
      if (pausedRef.current) {
        el.pause();
        return;
      }
      try {
        el.muted = true;
        await el.play();
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '无法自动播放');
        }
      }
    };

    const onError = () => {
      if (!cancelled) {
        setError('视频加载失败（请确认已使用 H.264 编码）');
      }
    };

    el.addEventListener('error', onError);
    if (el.readyState >= 2) {
      void tryPlay();
    } else {
      el.addEventListener('loadeddata', tryPlay, { once: true });
    }

    return () => {
      cancelled = true;
      el.removeEventListener('error', onError);
      el.removeEventListener('loadeddata', tryPlay);
    };
  }, [src]);

  useEffect(() => {
    const el = videoRef.current;
    if (!el) return;

    if (paused) {
      el.pause();
      return;
    }

    let cancelled = false;
    const resume = async () => {
      try {
        el.muted = true;
        await el.play();
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : '无法自动播放');
        }
      }
    };
    void resume();
    return () => {
      cancelled = true;
    };
  }, [paused]);

  return (
    <div className="relative aspect-video bg-slate-950">
      <video
        ref={videoRef}
        className="absolute inset-0 h-full w-full object-cover"
        src={src}
        autoPlay={!paused}
        muted
        loop
        playsInline
        preload="auto"
      />
      <div className="pointer-events-none absolute left-1.5 top-1.5 rounded bg-black/45 px-1.5 py-0.5 text-[8px] font-medium tracking-wide text-cyan-100/90">
        识别视频 · {label}
        {paused ? ' · 已暂停' : ''}
      </div>
      {error && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/70 px-3 text-center text-[10px] text-amber-200">
          {error}
        </div>
      )}
    </div>
  );
}

export function ClusterRecognitionVideoPanel({
  windows,
  onClose,
  visible = true,
  paused = false,
  recognized = null,
}: ClusterRecognitionVideoPanelProps) {
  const merged = useMemo(() => {
    if (windows.length === 0) return null;
    const targetIds = Array.from(new Set(windows.map((w) => w.target_id)));
    const confidence = Math.max(...windows.map((w) => w.confidence));
    const targetType = windows[0].target_type;
    const isBda = windows.some((w) => w.bda);
    return {
      targetIds,
      confidence,
      targetType,
      isBda,
      windowIds: windows.map((w) => w.window_id),
    };
  }, [windows]);

  if (!merged) return null;

  const titleTargets =
    merged.targetIds.length <= 2
      ? merged.targetIds.join(' / ')
      : `${merged.targetIds[0]} 等 ${merged.targetIds.length} 个`;

  // 累计已识别数量，与任务进度条的「识别 X/Y」保持一致
  const recognizedText =
    recognized && typeof recognized.identified === 'number'
      ? `已识别 ${recognized.identified}${
          typeof recognized.required === 'number' ? `/${recognized.required}` : ''
        }`
      : '';

  const handleClose = () => {
    merged.windowIds.forEach((id) => onClose(id));
  };

  return (
    <div
      className={`pointer-events-none absolute inset-0 z-[420] ${visible ? '' : 'invisible'}`}
      aria-hidden={!visible}
    >
      <div
        className={`${visible ? 'pointer-events-auto' : 'pointer-events-none'} absolute right-16 top-4 w-72`}
      >
        <div className="overflow-hidden rounded-lg border border-cyan-500/40 bg-slate-950/95 shadow-2xl shadow-cyan-900/30">
          <div className="flex items-center justify-between border-b border-cyan-500/20 bg-cyan-950/40 px-2.5 py-1.5">
            <div className="flex min-w-0 items-center gap-1.5">
              <Video className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
              <div className="min-w-0">
                <div className="truncate text-[11px] font-semibold text-cyan-100">
                  {merged.isBda ? '毁伤评估' : '目标识别'} · {titleTargets}
                  {recognizedText ? ` · ${recognizedText}` : ''}
                </div>
                <div className="truncate text-[9px] text-cyan-300/70">
                  {merged.targetType} · 置信度 {(merged.confidence * 100).toFixed(0)}%
                  {recognizedText
                    ? ` · ${recognizedText}`
                    : merged.targetIds.length > 1
                      ? ` · ${merged.targetIds.length} 目标`
                      : ''}
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={handleClose}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              aria-label="关闭视频窗口"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <RecognitionVideoPlayer
            label={recognizedText ? `${titleTargets} · ${recognizedText}` : titleTargets}
            paused={paused}
          />
        </div>
      </div>
    </div>
  );
}

export default ClusterRecognitionVideoPanel;
