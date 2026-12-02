import { memo, useEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { useMap } from 'react-leaflet';
import * as Leaflet from 'leaflet';
import { domToBlob } from 'modern-screenshot';
import toast from 'react-hot-toast';
import {
  Circle,
  PenLine,
  Square,
  PencilRuler,
  Pencil,
  Trash2,
  Printer,
  Cog,
  Wrench,
  ChevronDown,
  ChevronRight,
  X,
} from 'lucide-react';
import {
  OVERLAY_PANEL_ACTION_BUTTON,
  OVERLAY_PANEL_BODY,
  OVERLAY_PANEL_HEADER,
  OVERLAY_PANEL_SHELL,
  OVERLAY_PANEL_SUBTITLE,
  OVERLAY_PANEL_TITLE,
} from '@/components/battlefield/ui/overlayPanelStyles';
import { api } from '@/lib/api';

type LoadedState = 'idle' | 'loading' | 'ready' | 'error';

const LOCAL_DRAW_MARKER_ICON = {
  iconUrl: '/map-dynamic-plot/libs/images/marker-icon.png',
  iconRetinaUrl: '/map-dynamic-plot/libs/images/marker-icon-2x.png',
  shadowUrl: '/map-dynamic-plot/libs/images/marker-shadow.png',
  iconSize: [25, 41] as [number, number],
  iconAnchor: [12, 41] as [number, number],
  popupAnchor: [1, -34] as [number, number],
  tooltipAnchor: [16, -28] as [number, number],
  shadowSize: [41, 41] as [number, number],
};

declare global {
  interface Window {
    L?: any;
    __mapDynamicPlotLoaded?: boolean;
    map?: any;
  }
}

function ensureCssOnce(href: string) {
  const id = `mdp-css:${href}`;
  if (document.getElementById(id)) return;
  const link = document.createElement('link');
  link.id = id;
  link.rel = 'stylesheet';
  link.href = href;
  document.head.appendChild(link);
}

function loadScriptOnce(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const id = `mdp-script:${src}`;
    if (document.getElementById(id)) {
      resolve();
      return;
    }
    const script = document.createElement('script');
    script.id = id;
    script.src = src;
    script.async = false;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`Failed to load ${src}`));
    document.head.appendChild(script);
  });
}

function ensureInlineStyleOnce(id: string, cssText: string) {
  if (document.getElementById(id)) return;
  const style = document.createElement('style');
  style.id = id;
  style.textContent = cssText;
  document.head.appendChild(style);
}

/** 截图前把 video 当前帧烘焙成 img，避免截图库抓不到视频内容 */
function proxyVideosForScreenshot(root: HTMLElement): () => void {
  const restorers: Array<() => void> = [];
  root.querySelectorAll('video').forEach((video) => {
    if (video.readyState < 2 || video.videoWidth <= 0 || video.videoHeight <= 0) return;
    try {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const img = document.createElement('img');
      img.src = canvas.toDataURL('image/png');
      img.alt = video.getAttribute('aria-label') || 'video-frame';
      img.setAttribute('data-screenshot-video-proxy', 'true');
      img.style.cssText = [
        'position:absolute',
        'inset:0',
        'width:100%',
        'height:100%',
        'object-fit:contain',
        'z-index:1',
        'pointer-events:none',
      ].join(';');
      const parent = video.parentElement;
      if (!parent) return;
      const prevPosition = parent.style.position;
      if (getComputedStyle(parent).position === 'static') {
        parent.style.position = 'relative';
      }
      const prevVisibility = video.style.visibility;
      video.style.visibility = 'hidden';
      parent.insertBefore(img, video);
      restorers.push(() => {
        img.remove();
        video.style.visibility = prevVisibility;
        parent.style.position = prevPosition;
      });
    } catch {
      // ignore single video failures
    }
  });
  return () => {
    restorers.forEach((restore) => restore());
  };
}

/**
 * Leaflet 的 map-pane / zoom-animated 使用 CSS transform，
 * 多数截图库克隆 DOM 时会丢偏移，导致紫框、航线、标注错位或消失。
 * 截图前把 transform 折算成 left/top。
 */
function flattenLeafletTransformsForScreenshot(root: HTMLElement): () => void {
  const restorers: Array<() => void> = [];
  const selectors = [
    '.leaflet-map-pane',
    '.leaflet-tile-container',
    '.leaflet-overlay-pane',
    '.leaflet-marker-pane',
    '.leaflet-tooltip-pane',
    '.leaflet-popup-pane',
    '.leaflet-shadow-pane',
    '.leaflet-zoom-animated',
  ].join(',');

  root.querySelectorAll(selectors).forEach((node) => {
    const el = node as HTMLElement;
    const style = window.getComputedStyle(el);
    const transform = style.transform;
    if (!transform || transform === 'none') return;

    const matrix = new DOMMatrixReadOnly(transform);
    const prev = {
      transform: el.style.transform,
      left: el.style.left,
      top: el.style.top,
      position: el.style.position,
    };
    const currentLeft = Number.parseFloat(style.left) || 0;
    const currentTop = Number.parseFloat(style.top) || 0;
    if (style.position === 'static') {
      el.style.position = 'relative';
    }
    el.style.transform = 'none';
    el.style.left = `${currentLeft + matrix.e}px`;
    el.style.top = `${currentTop + matrix.f}px`;
    restorers.push(() => {
      el.style.transform = prev.transform;
      el.style.left = prev.left;
      el.style.top = prev.top;
      el.style.position = prev.position;
    });
  });

  return () => {
    // 逆序恢复，避免父子层叠顺序问题
    for (let i = restorers.length - 1; i >= 0; i -= 1) {
      restorers[i]();
    }
  };
}

async function ensureMapDynamicPlotRuntime() {
  if (window.__mapDynamicPlotLoaded) return;

  // 让 map-dynamic-plot 的脚本能拿到全局 L（其代码以 window.L 扩展为主）
  if (!window.L) {
    window.L = Leaflet;
  }

  // 样式（原版依赖）
  ensureCssOnce('/map-dynamic-plot/libs/leaflet.css');
  ensureCssOnce('/map-dynamic-plot/src/leaflet.draw.css');
  ensureCssOnce('/map-dynamic-plot/css/easy-button.css');
  ensureCssOnce('/map-dynamic-plot/dist/all.css');
  ensureCssOnce('/map-dynamic-plot/libs/leaflet-ruler.css');
  ensureInlineStyleOnce(
    'mdp-hide-default-toolbar',
    `
      .leaflet-draw.leaflet-control,
      .leaflet-ruler {
        display: none !important;
      }
    `,
  );

  // 重要：保持与 Map.html 接近的加载顺序（否则自定义 handler 可能找不到基类）
  const scripts = [
    '/map-dynamic-plot/src/plot/Plot.js',
    '/map-dynamic-plot/src/plot/Fine_Arrow.js',
    '/map-dynamic-plot/src/plot/Attack_Arrow.js',
    '/map-dynamic-plot/src/plot/Double_Arrow.js',
    '/map-dynamic-plot/src/plot/Straight_Arrow.js',
    '/map-dynamic-plot/src/plot/Assault_Arrow.js',
    '/map-dynamic-plot/src/plot/Tailed_Attack_Arrow.js',
    '/map-dynamic-plot/src/plot/Squad_Arrow.js',
    '/map-dynamic-plot/src/plot/Tailed_Squad_Arrow.js',
    '/map-dynamic-plot/src/plot/Ellipse.js',
    '/map-dynamic-plot/src/plot/Lune.js',
    '/map-dynamic-plot/src/plot/Sector.js',
    '/map-dynamic-plot/src/plot/Closed_Curve.js',
    '/map-dynamic-plot/src/plot/Gathering_Place.js',
    '/map-dynamic-plot/src/plot/Arc.js',
    '/map-dynamic-plot/src/plot/Curve.js',
    '/map-dynamic-plot/libs/leaflet-roughcanvas.js',
    '/map-dynamic-plot/src/Leaflet.draw.js',
    '/map-dynamic-plot/src/Constants.js',
    '/map-dynamic-plot/src/Leaflet.Draw.Event.js',
    '/map-dynamic-plot/libs/leaflet.migrationLayer-src.js',
    '/map-dynamic-plot/src/Toolbar.js',
    '/map-dynamic-plot/src/Tooltip.js',
    '/map-dynamic-plot/src/ext/PlotUtils.js',
    '/map-dynamic-plot/src/ext/GeometryUtil.js',
    '/map-dynamic-plot/src/ext/LatLngUtil.js',
    '/map-dynamic-plot/src/ext/LineUtil.Intersect.js',
    '/map-dynamic-plot/src/ext/Polygon.Intersect.js',
    '/map-dynamic-plot/src/ext/Polyline.Intersect.js',
    '/map-dynamic-plot/src/ext/TouchEvents.js',
    '/map-dynamic-plot/src/draw/DrawToolbar.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Feature.js',
    '/map-dynamic-plot/src/draw/handler/Draw.SimpleShape.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Polyline.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Marker.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Circle.js',
    '/map-dynamic-plot/src/draw/handler/Draw.CircleMarker.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Polygon.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Plot.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Fine_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Rectangle.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Attack_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Double_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Lune.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Assault_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Ellipse.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Squad_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Straight_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Tailed_Attack_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Tailed_Squad_Arrow.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Sector.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Closed_Curve.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Gathering_Place.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Arc.js',
    '/map-dynamic-plot/src/draw/handler/Draw.Curve.js',
    '/map-dynamic-plot/src/draw/handler/Draw.FlowLine.js',
    '/map-dynamic-plot/src/edit/EditToolbar.js',
    '/map-dynamic-plot/src/edit/handler/EditToolbar.Edit.js',
    '/map-dynamic-plot/src/edit/handler/EditToolbar.Delete.js',
    '/map-dynamic-plot/src/Control.Draw.js',
    '/map-dynamic-plot/src/edit/handler/Edit.Poly.js',
    '/map-dynamic-plot/src/edit/handler/Edit.SimpleShape.js',
    '/map-dynamic-plot/src/edit/handler/Edit.Rectangle.js',
    '/map-dynamic-plot/src/edit/handler/Edit.Plot.js',
    '/map-dynamic-plot/src/edit/handler/Edit.Marker.js',
    '/map-dynamic-plot/src/edit/handler/Edit.CircleMarker.js',
    '/map-dynamic-plot/src/edit/handler/Edit.Circle.js',
    '/map-dynamic-plot/src/edit/handler/Edit.FlowLine.js',
    '/map-dynamic-plot/javascript/easy-button.js',
    '/map-dynamic-plot/libs/perfect-scrollbar.js',
    '/map-dynamic-plot/libs/leaflet-ruler.js',
    '/map-dynamic-plot/libs/heatleaflet.js',
    '/map-dynamic-plot/libs/realworld.10000.js',
    '/map-dynamic-plot/dist/esri-leaflet.js',
    '/map-dynamic-plot/dist/Leaflet.VectorGrid.bundled.js',
  ];

  for (const src of scripts) {
    // eslint-disable-next-line no-await-in-loop
    await loadScriptOnce(src);
  }

  // 兜底：该仓库里的部分 handler 会在继承时覆盖掉 drawError，
  // 但 Draw.Polyline.initialize 会无条件访问 this.options.drawError.message。
  // 这里统一补齐默认值，避免控制条初始化阶段崩溃。
  const defaultDrawError = { color: '#b00b00', timeout: 1000, message: '边界不可交叉' };
  const ensureHandlerDrawError = (handler: any) => {
    if (!handler?.prototype) return;
    if (!handler.prototype.options) handler.prototype.options = {};
    if (!handler.prototype.options.drawError) {
      handler.prototype.options.drawError = { ...defaultDrawError };
    } else {
      handler.prototype.options.drawError = {
        ...defaultDrawError,
        ...handler.prototype.options.drawError,
      };
    }
  };
  ensureHandlerDrawError(window.L?.Draw?.Polyline);
  ensureHandlerDrawError(window.L?.Draw?.Polygon);
  ensureHandlerDrawError(window.L?.Draw?.Plot);
  ensureHandlerDrawError(window.L?.Draw?.Fine_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Attack_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Double_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Arc);
  ensureHandlerDrawError(window.L?.Draw?.Straight_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Curve);
  ensureHandlerDrawError(window.L?.Draw?.Closed_Curve);
  ensureHandlerDrawError(window.L?.Draw?.Gathering_Place);
  ensureHandlerDrawError(window.L?.Draw?.Lune);
  ensureHandlerDrawError(window.L?.Draw?.Ellipse);
  ensureHandlerDrawError(window.L?.Draw?.Assault_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Sector);
  ensureHandlerDrawError(window.L?.Draw?.Squad_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Tailed_Attack_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.Tailed_Squad_Arrow);
  ensureHandlerDrawError(window.L?.Draw?.FlowLine);

  window.__mapDynamicPlotLoaded = true;
}

type MenuLeafItem = {
  key: string;
  label: string;
  action?: () => void;
  icon?: any;
  subItems?: MenuLeafItem[];
  content?: ReactNode;
};

type SectionItem = MenuLeafItem & { icon: any };

function MenuItemNode({
  item,
  depth,
  expandedItems,
  onToggleExpand,
}: {
  item: MenuLeafItem;
  depth: number;
  expandedItems: Set<string>;
  onToggleExpand: (key: string) => void;
}) {
  const hasChildren = Boolean(item.subItems && item.subItems.length > 0);
  const hasContent = Boolean(item.content);
  const isExpanded = expandedItems.has(item.key);
  const Icon = item.icon;

  return (
    <div>
      <button
        type="button"
        onClick={() => {
          item.action?.();
          if (hasChildren || hasContent) {
            onToggleExpand(item.key);
          }
        }}
        className={`flex w-full items-center justify-between gap-2 rounded-md px-1 py-1 text-left transition-colors hover:bg-slate-700/40 ${
          depth === 0 ? 'text-[11px] text-slate-100' : 'text-[11px] text-slate-300'
        }`}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {Icon ? (
            <Icon className={`h-3 w-3 shrink-0 ${depth === 0 ? 'text-blue-300' : 'text-slate-500'}`} />
          ) : null}
          <span className="truncate">{item.label}</span>
        </span>
        {(hasChildren || hasContent) && (
          isExpanded ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-slate-500" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-slate-500" />
          )
        )}
      </button>
      {(hasChildren || hasContent) && isExpanded && (
        <div className={`${depth === 0 ? 'ml-4' : 'ml-3'} mt-0.5 space-y-0.5 border-l border-slate-700/80 pl-2`}>
          {item.content ? (
            <div className="rounded-md border border-slate-700/80 bg-slate-900/80 px-2 py-1.5">
              {item.content}
            </div>
          ) : null}
          {item.subItems?.map((subItem) => (
            <MenuItemNode
              key={subItem.key}
              item={subItem}
              depth={depth + 1}
              expandedItems={expandedItems}
              onToggleExpand={onToggleExpand}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function MenuSection({
  title,
  titleIcon: TitleIcon,
  items,
  defaultOpen = true,
}: {
  title: string;
  titleIcon: any;
  items: SectionItem[];
  defaultOpen?: boolean;
}) {
  const [isSectionExpanded, setIsSectionExpanded] = useState(defaultOpen);
  const [expandedItems, setExpandedItems] = useState<Set<string>>(new Set());

  const toggleExpand = (key: string) => {
    setExpandedItems((prev) => {
      const next = new Set(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  };

  return (
    <div className="overflow-hidden rounded-lg border border-slate-700/80 bg-slate-800/50">
      <button
        type="button"
        onClick={() => setIsSectionExpanded(!isSectionExpanded)}
        className="flex w-full items-center justify-between px-2.5 py-1.5 text-left hover:bg-slate-700/40"
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <TitleIcon className="h-3 w-3 shrink-0 text-blue-300" />
          <span className="text-[11px] font-semibold text-slate-200">{title}</span>
        </span>
        <span className="text-[10px] text-slate-500">{isSectionExpanded ? '收起' : '展开'}</span>
      </button>
      {isSectionExpanded && (
        <div className="space-y-0.5 border-t border-slate-700/80 px-2 py-1.5">
          {items.map((item) => (
            <MenuItemNode
              key={item.key}
              item={item}
              depth={0}
              expandedItems={expandedItems}
              onToggleExpand={toggleExpand}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * 2D 地图标绘图层（方案 B）。
 * - 复用 `public/map-dynamic-plot` 下原版脚本（不改其业务逻辑）
 * - 将其扩展能力挂到当前 react-leaflet 的 map 实例上
 */
function PlotDrawLayer({
  toolsVisible = false,
  symbolsVisible = true,
  onCloseTools,
}: {
  /** 右侧标绘工具面板（绘制菜单） */
  toolsVisible?: boolean;
  /** 地图上已绘制符号的显示/隐藏 */
  symbolsVisible?: boolean;
  /** 关闭标绘工具面板 */
  onCloseTools?: () => void;
}) {
  const map = useMap();
  const drawnGroupRef = useRef<any | null>(null);
  const drawControlRef = useRef<any | null>(null);
  const rulerRef = useRef<any | null>(null);
  const heatLayerRef = useRef<any | null>(null);
  const toolsPanelRef = useRef<HTMLDivElement | null>(null);
  const heatMapDrawRef = useRef(false);
  const heatPressureRef = useRef(800);
  const [heatPressure, setHeatPressure] = useState(800);
  const [state, setState] = useState<LoadedState>('idle');
  const [screenshotPreview, setScreenshotPreview] = useState<{
    url: string;
    blob: Blob;
    filename: string;
  } | null>(null);
  const screenshotPreviewRef = useRef(screenshotPreview);
  screenshotPreviewRef.current = screenshotPreview;
  const [screenshotSaving, setScreenshotSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function boot() {
      try {
        setState('loading');
        await ensureMapDynamicPlotRuntime();
        if (cancelled) return;

        const L = window.L;
        if (!L?.Control?.Draw || !L?.FeatureGroup) {
          throw new Error('Leaflet draw runtime not available');
        }
        window.map = map;

        // 复刻原版核心：drawnItems + drawControl
        const drawnItems = new L.FeatureGroup();
        drawnItems.addTo(map);
        drawnGroupRef.current = drawnItems;

        const drawControl = new L.Control.Draw({
          draw: {
            position: 'topright',
            polyline: { metric: true },
            polygon: {
              allowIntersection: false,
              drawError: { color: '#b00b00', timeout: 1000 },
              shapeOptions: { color: '#FF1493' },
              showArea: true,
            },
            circle: { shapeOptions: { color: '#662d91' } },
            marker: { icon: new L.Icon.Default(LOCAL_DRAW_MARKER_ICON) },
            fine_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            attack_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            double_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            arc: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            straight_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            curve: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            closed_curve: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            gathering_place: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            lune: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            ellipse: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            assault_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            sector: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            squad_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            tailed_attack_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            tailed_squad_arrow: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
            flowline: { metric: true, drawError: { color: '#b00b00', timeout: 1000 } },
          },
          edit: {
            featureGroup: drawnItems,
          },
        });

        map.addControl(drawControl);
        drawControlRef.current = drawControl;

        if (L.control?.ruler) {
          const ruler = L.control.ruler();
          map.addControl(ruler);
          rulerRef.current = ruler;
        }

        map.on('draw:created', (e: any) => {
          drawnItems.addLayer(e.layer);
        });

        // 初始化热力图
        if (window.L?.heatLayer) {
          const heat = window.L.heatLayer([[0, 0, 0]]);
          heatLayerRef.current = heat;
        }

        // 热力图点击事件
        map.on('click', (e: any) => {
          if (heatMapDrawRef.current && heatLayerRef.current) {
            const latlng = e.latlng;
            heatLayerRef.current.addLatLng([latlng.lat, latlng.lng, heatPressureRef.current]);
          }
        });

        setState('ready');
      } catch (err) {
        // 失败也不阻塞战场地图，只是禁用标绘
        console.error('[PlotDrawLayer] boot failed', err);
        if (!cancelled) setState('error');
      }
    }

    void boot();
    return () => {
      cancelled = true;
      try {
        if (rulerRef.current) map.removeControl(rulerRef.current);
      } catch {
        // ignore
      }
      try {
        if (drawControlRef.current) map.removeControl(drawControlRef.current);
      } catch {
        // ignore
      }
      try {
        if (drawnGroupRef.current) map.removeLayer(drawnGroupRef.current);
      } catch {
        // ignore
      }
      rulerRef.current = null;
      drawControlRef.current = null;
      drawnGroupRef.current = null;
    };
  }, [map]);

  useEffect(() => {
    if (toolsVisible) return;
    try {
      drawControlRef.current?._toolbars?.draw?.disable?.();
    } catch {
      // ignore
    }
    try {
      drawControlRef.current?._toolbars?.edit?.disable?.();
    } catch {
      // ignore
    }
    try {
      if (rulerRef.current?._measuring) {
        rulerRef.current?._toggleMeasure?.();
      }
    } catch {
      // ignore
    }
    heatMapDrawRef.current = false;
  }, [toolsVisible]);

  useEffect(() => {
    const group = drawnGroupRef.current;
    const heat = heatLayerRef.current;
    if (!group) return;
    try {
      if (symbolsVisible) {
        if (!map.hasLayer(group)) group.addTo(map);
        if (heat && heat._map == null && Array.isArray(heat._latlngs) && heat._latlngs.length > 0) {
          heat.addTo(map);
        }
      } else {
        if (map.hasLayer(group)) map.removeLayer(group);
        if (heat && heat._map) map.removeLayer(heat);
      }
    } catch {
      // ignore
    }
  }, [symbolsVisible, map, state]);

  const activateDraw = (type: string) => {
    const mode = drawControlRef.current?._toolbars?.draw?._modes?.[type];
    if (!mode?.handler) return;
    if (mode.handler.enabled()) {
      mode.handler.disable();
      return;
    }
    mode.handler.enable();
  };

  const actionDrawCompleteShape = (type: string) => {
    const handler = drawControlRef.current?._toolbars?.draw?._modes?.[type]?.handler;
    if (handler?.enabled?.() && Array.isArray(handler?._markers) && handler.completeShape) {
      handler.completeShape();
    }
  };

  const actionDrawDeleteLastVertex = (type: string) => {
    const handler = drawControlRef.current?._toolbars?.draw?._modes?.[type]?.handler;
    if (handler?.enabled?.() && Array.isArray(handler?._markers) && handler.deleteLastVertex) {
      handler.deleteLastVertex();
    }
  };

  const actionDrawDisable = () => {
    drawControlRef.current?._toolbars?.draw?.disable?.();
  };

  const activateEdit = (type: 'edit' | 'remove') => {
    const handler = drawControlRef.current?._toolbars?.edit?._modes?.[type]?.handler;
    if (handler?.enable) {
      handler.enable();
    }
  };

  const actionEditDisable = (type: 'edit' | 'remove' | 'styleEditor') => {
    drawControlRef.current?._toolbars?.edit?.disable?.();
  };

  const actionEditSave = () => {
    drawControlRef.current?._toolbars?.edit?._save?.();
  };

  const actionEditClearAllLayers = () => {
    drawControlRef.current?._toolbars?.edit?._clearAllLayers?.();
  };

  const dismissScreenshotPreview = () => {
    setScreenshotPreview((prev) => {
      if (prev?.url) URL.revokeObjectURL(prev.url);
      return null;
    });
  };

  const capturePageScreenshot = async () => {
    const panel = toolsPanelRef.current;
    const prevVisibility = panel?.style.visibility;
    if (panel) panel.style.visibility = 'hidden';

    const loadingId = toast.loading('正在截图…');
    let restoreVideos: (() => void) | null = null;
    let restoreLeaflet: (() => void) | null = null;
    try {
      // 只截地图主区域，排除顶部「节点行为」工具栏
      const captureTarget =
        (map.getContainer().closest('[data-battlefield-overlay-root]') as HTMLElement | null)
        ?? (map.getContainer().parentElement as HTMLElement | null)
        ?? map.getContainer();

      // 等标绘面板隐藏后完成一帧绘制，再截取
      await new Promise<void>((resolve) => {
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
      });

      restoreVideos = proxyVideosForScreenshot(captureTarget);
      restoreLeaflet = flattenLeafletTransformsForScreenshot(captureTarget);

      await new Promise<void>((resolve) => {
        requestAnimationFrame(() => resolve());
      });

      const blob = await domToBlob(captureTarget, {
        quality: 1,
        scale: Math.min(window.devicePixelRatio || 1, 2),
        backgroundColor: '#0b1120',
        filter: (el) => {
          if (!(el instanceof Element)) return true;
          if (el.getAttribute('data-screenshot-preview') === 'true') return false;
          if (panel && (el === panel || panel.contains(el))) return false;
          return true;
        },
      });
      if (!blob) throw new Error('截图生成失败');

      const stamp = new Date()
        .toISOString()
        .replace(/[-:TZ.]/g, '')
        .slice(0, 14);
      const filename = `battlefield_${stamp}.png`;
      const url = URL.createObjectURL(blob);

      setScreenshotPreview((prev) => {
        if (prev?.url) URL.revokeObjectURL(prev.url);
        return { url, blob, filename };
      });
      toast.success('截图已生成，请预览后保存', { id: loadingId });
    } catch (err: any) {
      toast.error(err?.message || '截图失败', { id: loadingId });
    } finally {
      restoreLeaflet?.();
      restoreVideos?.();
      if (panel) panel.style.visibility = prevVisibility || '';
    }
  };

  const saveScreenshotPreview = async () => {
    if (!screenshotPreview || screenshotSaving) return;
    setScreenshotSaving(true);
    const loadingId = toast.loading('正在保存…');
    try {
      const formData = new FormData();
      formData.append('file', screenshotPreview.blob, screenshotPreview.filename);
      const { data } = await api.post<{ filename: string; path: string; url: string }>(
        '/api/v1/screenshots',
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } },
      );
      toast.success(`截图已保存：${data.filename}`, { id: loadingId });
      dismissScreenshotPreview();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      toast.error(typeof detail === 'string' ? detail : '截图保存失败', { id: loadingId });
    } finally {
      setScreenshotSaving(false);
    }
  };

  useEffect(() => {
    return () => {
      const current = screenshotPreviewRef.current;
      if (current?.url) URL.revokeObjectURL(current.url);
    };
  }, []);

  // 热力图功能
  const HeatMapStart = () => {
    heatMapDrawRef.current = true;
    if (heatLayerRef.current) {
      heatLayerRef.current.addTo(map);
    }
  };

  const HeatMapBack = () => {
    if (heatLayerRef.current) {
      const latlngs = heatLayerRef.current.getLatLngs?.();
      if (latlngs && latlngs.length > 1) {
        latlngs.pop();
        heatLayerRef.current.setLatLngs(latlngs);
      }
    }
  };

  const HeatMapStop = () => {
    heatMapDrawRef.current = false;
    if (heatLayerRef.current) {
      map.removeLayer(heatLayerRef.current);
    }
  };

  const HeatMapRemove = () => {
    heatMapDrawRef.current = false;
    if (heatLayerRef.current) {
      heatLayerRef.current.setLatLngs([[0, 0, 0]]);
      map.removeLayer(heatLayerRef.current);
    }
  };

  const alterHeatMap = (value: number) => {
    heatPressureRef.current = value;
    setHeatPressure(value);
  };

  const buildCompleteDeleteCancelMenu = (
    type: string,
    options: { allowComplete?: boolean; allowDeleteLastVertex?: boolean } = {},
  ): MenuLeafItem[] => {
    const actions: MenuLeafItem[] = [];
    if (options.allowComplete !== false) {
      actions.push({ key: `${type}_complete`, label: '完成', action: () => actionDrawCompleteShape(type) });
    }
    if (options.allowDeleteLastVertex) {
      actions.push({ key: `${type}_delete_last_vertex`, label: '删除上一节点', action: () => actionDrawDeleteLastVertex(type) });
    }
    actions.push({ key: `${type}_cancel`, label: '取消', action: actionDrawDisable });
    return actions;
  };

  if (state === 'error') return null;
  if (!toolsVisible && !screenshotPreview) return null;

  const overlayHost =
    map.getContainer().closest('[data-battlefield-overlay-root]')
    ?? map.getContainer().parentElement;
  if (!overlayHost) return null;

  return createPortal(
    <>
      {toolsVisible ? (
    <div
      ref={toolsPanelRef}
      className={`pointer-events-auto absolute right-14 top-4 z-[580] w-[280px] ${OVERLAY_PANEL_SHELL}`}
      onMouseDown={(event) => event.stopPropagation()}
      onDoubleClick={(event) => event.stopPropagation()}
      onWheel={(event) => event.stopPropagation()}
    >
      <div className={OVERLAY_PANEL_HEADER}>
        <div className="flex min-w-0 items-center gap-2">
          <Pencil className="h-3.5 w-3.5 shrink-0 text-blue-300" />
          <h3 className={OVERLAY_PANEL_TITLE}>态势符号</h3>
        </div>
        <button
          type="button"
          onClick={onCloseTools}
          className={OVERLAY_PANEL_ACTION_BUTTON}
          title="关闭"
          aria-label="关闭态势符号"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className={`${OVERLAY_PANEL_BODY} max-h-[min(70vh,520px)] space-y-1.5 scrollbar-thin scrollbar-track-transparent scrollbar-thumb-slate-700`}>
      <MenuSection
        title="态势符号绘制"
        titleIcon={Cog}
        items={[
          {
            key: 'point',
            label: '点绘制',
            icon: Circle,
            subItems: [
              {
                key: 'circlemarker',
                label: '圆点',
                action: () => activateDraw('circlemarker'),
                subItems: [{ key: 'circlemarker_cancel', label: '取消', action: actionDrawDisable }],
              },
              {
                key: 'marker',
                label: '定位',
                action: () => activateDraw('marker'),
                subItems: [{ key: 'marker_cancel', label: '取消', action: actionDrawDisable }],
              },
              {
                key: 'heatmap',
                label: '热力图',
                content: (
                  <input
                    className="w-full rounded-md border border-slate-600 bg-slate-900 px-2 py-1 text-[11px] text-slate-200 outline-none focus:border-blue-500/50"
                    type="number"
                    step="1"
                    value={heatPressure}
                    onChange={(event) => {
                      const nextValue = Number(event.target.value);
                      if (Number.isFinite(nextValue)) {
                        alterHeatMap(nextValue);
                      }
                    }}
                  />
                ),
                subItems: [
                  {
                    key: 'heatmap_start',
                    label: '开始绘制',
                    action: HeatMapStart,
                  },
                  { key: 'heatmap_save', label: '保存', action: HeatMapStop },
                  { key: 'heatmap_back', label: '撤销上一步', action: HeatMapBack },
                  { key: 'heatmap_remove', label: '全部移除', action: HeatMapRemove },
                ],
              },
            ],
          },
          {
            key: 'line',
            label: '线绘制',
            icon: PenLine,
            subItems: [
              {
                key: 'polyline',
                label: '折线',
                action: () => activateDraw('polyline'),
                subItems: buildCompleteDeleteCancelMenu('polyline', { allowDeleteLastVertex: true }),
              },
              {
                key: 'arc',
                label: '弧线',
                action: () => activateDraw('arc'),
                subItems: buildCompleteDeleteCancelMenu('arc', { allowDeleteLastVertex: true }),
              },
              {
                key: 'curve',
                label: '曲线',
                action: () => activateDraw('curve'),
                subItems: buildCompleteDeleteCancelMenu('curve', { allowDeleteLastVertex: true }),
              },
              {
                key: 'straight_arrow',
                label: '细箭头',
                action: () => activateDraw('straight_arrow'),
                subItems: buildCompleteDeleteCancelMenu('straight_arrow'),
              },
              {
                key: 'flowline',
                label: '迁徙',
                action: () => activateDraw('flowline'),
                subItems: buildCompleteDeleteCancelMenu('flowline'),
              },
            ],
          },
          {
            key: 'face',
            label: '面绘制',
            icon: Square,
            subItems: [
              {
                key: 'polygon',
                label: '多边形',
                action: () => activateDraw('polygon'),
                subItems: buildCompleteDeleteCancelMenu('polygon', { allowDeleteLastVertex: true }),
              },
              {
                key: 'rectangle',
                label: '矩形',
                action: () => activateDraw('rectangle'),
                subItems: [{ key: 'rectangle_cancel', label: '取消', action: actionDrawDisable }],
              },
              {
                key: 'circle',
                label: '圆',
                action: () => activateDraw('circle'),
                subItems: [{ key: 'circle_cancel', label: '取消', action: actionDrawDisable }],
              },
              {
                key: 'ellipse',
                label: '椭圆',
                action: () => activateDraw('ellipse'),
                subItems: [{ key: 'ellipse_cancel', label: '取消', action: actionDrawDisable }],
              },
              {
                key: 'lune',
                label: '弓形',
                action: () => activateDraw('lune'),
                subItems: buildCompleteDeleteCancelMenu('lune', { allowDeleteLastVertex: true }),
              },
              {
                key: 'sector',
                label: '扇形',
                action: () => activateDraw('sector'),
                subItems: buildCompleteDeleteCancelMenu('sector', { allowDeleteLastVertex: true }),
              },
              {
                key: 'closed_curve',
                label: '曲线面',
                action: () => activateDraw('closed_curve'),
                subItems: buildCompleteDeleteCancelMenu('closed_curve', { allowDeleteLastVertex: true }),
              },
              {
                key: 'gathering_place',
                label: '聚集地',
                action: () => activateDraw('gathering_place'),
                subItems: buildCompleteDeleteCancelMenu('gathering_place', { allowDeleteLastVertex: true }),
              },
              {
                key: 'double_arrow',
                label: '夹击',
                action: () => activateDraw('double_arrow'),
                subItems: buildCompleteDeleteCancelMenu('double_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'fine_arrow',
                label: '直行',
                action: () => activateDraw('fine_arrow'),
                subItems: buildCompleteDeleteCancelMenu('fine_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'assault_arrow',
                label: '突击',
                action: () => activateDraw('assault_arrow'),
                subItems: buildCompleteDeleteCancelMenu('assault_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'attack_arrow',
                label: '进攻',
                action: () => activateDraw('attack_arrow'),
                subItems: buildCompleteDeleteCancelMenu('attack_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'tailed_attack_arrow',
                label: '燕尾进攻',
                action: () => activateDraw('tailed_attack_arrow'),
                subItems: buildCompleteDeleteCancelMenu('tailed_attack_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'squad_arrow',
                label: '战斗',
                action: () => activateDraw('squad_arrow'),
                subItems: buildCompleteDeleteCancelMenu('squad_arrow', { allowDeleteLastVertex: true }),
              },
              {
                key: 'tailed_squad_arrow',
                label: '燕尾战斗',
                action: () => activateDraw('tailed_squad_arrow'),
                subItems: buildCompleteDeleteCancelMenu('tailed_squad_arrow', { allowDeleteLastVertex: true }),
              },
            ],
          },
        ]}
      />
      <MenuSection
        title="态势符号编辑"
        titleIcon={PencilRuler}
        items={[
          {
            key: 'node_edit',
            label: '节点编辑',
            icon: PencilRuler,
            subItems: [
              { key: 'edit_start', label: '开始编辑', action: () => activateEdit('edit') },
              { key: 'edit_save', label: '保存', action: actionEditSave },
              { key: 'edit_cancel', label: '取消', action: () => actionEditDisable('edit') },
            ],
          },
          {
            key: 'delete_elements',
            label: '删除要素',
            icon: Trash2,
            subItems: [
              { key: 'remove_start', label: '开始删除', action: () => activateEdit('remove') },
              { key: 'remove_save', label: '保存', action: actionEditSave },
              { key: 'remove_all', label: '全部删除', action: actionEditClearAllLayers },
              { key: 'remove_cancel', label: '取消', action: () => actionEditDisable('remove') },
            ],
          },
        ]}
      />
      <MenuSection
        title="工具"
        titleIcon={Wrench}
        defaultOpen={false}
        items={[
          {
            key: 'print',
            label: '打印',
            icon: Printer,
            action: () => {
              void capturePageScreenshot();
            },
          },
        ]}
      />
      </div>
    </div>
      ) : null}

      {screenshotPreview ? (
        <div
          data-screenshot-preview="true"
          className="pointer-events-auto absolute inset-0 z-[700] flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-[2px]"
          onMouseDown={(event) => event.stopPropagation()}
          onDoubleClick={(event) => event.stopPropagation()}
          onWheel={(event) => event.stopPropagation()}
        >
          <div className={`flex max-h-full w-full max-w-5xl flex-col ${OVERLAY_PANEL_SHELL}`}>
            <div className={OVERLAY_PANEL_HEADER}>
              <div className="min-w-0">
                <h3 className={OVERLAY_PANEL_TITLE}>态势预览</h3>
                <p className={OVERLAY_PANEL_SUBTITLE}>{screenshotPreview.filename}</p>
              </div>
              <button
                type="button"
                onClick={dismissScreenshotPreview}
                className={OVERLAY_PANEL_ACTION_BUTTON}
                title="关闭"
                aria-label="关闭态势预览"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-auto bg-slate-950/60 p-3">
              <img
                src={screenshotPreview.url}
                alt="态势预览"
                className="mx-auto max-h-[min(70vh,720px)] w-auto max-w-full rounded-md border border-slate-700 object-contain"
              />
            </div>
            <div className="flex items-center justify-end gap-2 border-t border-slate-700 bg-slate-800 px-3 py-2">
              <button
                type="button"
                onClick={dismissScreenshotPreview}
                className="rounded-md border border-slate-600 bg-slate-800 px-3 py-1.5 text-[12px] text-slate-200 transition-colors hover:bg-slate-700"
              >
                取消
              </button>
              <button
                type="button"
                disabled={screenshotSaving}
                onClick={() => {
                  void saveScreenshotPreview();
                }}
                className="rounded-md border border-blue-500/40 bg-blue-500/20 px-3 py-1.5 text-[12px] font-medium text-blue-200 transition-colors hover:bg-blue-500/30 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {screenshotSaving ? '保存中…' : '保存'}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>,
    overlayHost,
  );
}

export default memo(PlotDrawLayer);

