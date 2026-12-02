/** Shared visual tokens for cluster control sidebar wizard steps. */
export const clusterSidebarUi = {
  field:
    'w-full rounded-lg border border-slate-700/35 bg-slate-800/25 px-2.5 py-1.5 text-[11px] text-slate-200 outline-none transition-all duration-200 focus:border-sky-500/35 focus:bg-slate-800/45 focus:ring-2 focus:ring-sky-500/10 disabled:opacity-50',
  fieldSm:
    'rounded-lg border border-slate-700/35 bg-slate-800/25 px-2 py-1 text-[10px] text-slate-200 outline-none transition-all duration-200 focus:border-sky-500/35 focus:ring-2 focus:ring-sky-500/10 disabled:opacity-50',
  label: 'text-[10px] font-medium tracking-wide text-slate-500',
  hint: 'text-[10px] leading-relaxed text-slate-500',
  value:
    'mt-1 rounded-lg border border-slate-700/30 bg-slate-900/35 px-2.5 py-1.5 font-mono text-[10px] leading-relaxed text-slate-400',
  stepBody: 'space-y-3',
  segmentRow:
    'flex gap-0.5 rounded-lg border border-slate-700/30 bg-slate-900/45 p-0.5',
  segmentBtn:
    'flex flex-1 items-center justify-center rounded-md px-2 py-1.5 text-[10px] font-medium transition-all duration-200 disabled:opacity-50',
  segmentBtnSm:
    'flex flex-1 items-center justify-center rounded-md px-1.5 py-1 text-[9px] font-medium transition-all duration-200 disabled:opacity-50',
  segmentActive: 'bg-sky-500/15 text-sky-100 ring-1 ring-sky-500/20',
  segmentIdle: 'text-slate-400 hover:bg-slate-800/55 hover:text-slate-200',
  btnBase:
    'inline-flex items-center justify-center gap-1.5 rounded-lg text-[11px] font-medium transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-45',
  btnPrimary: 'bg-sky-600 text-white shadow-md shadow-sky-950/25 hover:bg-sky-500',
  btnSecondary: 'border border-slate-700/40 bg-slate-800/30 text-slate-400 hover:border-slate-600/50 hover:bg-slate-800/50 hover:text-slate-300',
  btnGhost: 'text-slate-400 hover:bg-slate-800/40 hover:text-slate-200',
  btnDanger: 'bg-rose-600/90 text-white shadow-md shadow-rose-950/20 hover:bg-rose-500',
  btnSuccess: 'bg-emerald-600/90 text-white shadow-md shadow-emerald-950/20 hover:bg-emerald-500',
  cmdBtnGrid: 'grid grid-cols-3 gap-1',
  cmdBtnGrid2: 'grid grid-cols-2 gap-1',
  cmdBtn:
    'inline-flex flex-col items-center justify-center gap-1 rounded-lg border px-1 py-2.5 text-[10px] font-medium transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-40',
  /** Execution panel card sections. */
  commandPanel: 'overflow-hidden rounded-xl border border-slate-700/20 bg-slate-900/35',
  commandPanelHeader:
    'flex w-full items-center justify-between gap-2 px-2.5 py-2 text-left transition-colors hover:bg-slate-800/20',
  commandPanelTitle: 'text-[11px] font-medium tracking-tight text-slate-300',
  commandPanelBody: 'space-y-2 border-t border-slate-700/15 px-2 pb-2.5 pt-2',
  statusBadge:
    'inline-flex items-center rounded-md bg-slate-800/45 px-1.5 py-0.5 text-[9px] tabular-nums text-slate-500 ring-1 ring-slate-700/25',
  /** Minimal tile grid for formation settings — unified, low-noise palette. */
  tileGrid: 'grid grid-cols-3 gap-1',
  tile:
    'flex flex-col items-center justify-center gap-1 rounded-lg border px-1 py-2.5 text-[10px] font-medium transition-all duration-200 disabled:cursor-not-allowed',
  tileIdle:
    'border-slate-700/20 bg-slate-800/20 text-slate-500 hover:border-slate-600/30 hover:bg-slate-800/40 hover:text-slate-300',
  tileSelected:
    'border-sky-500/35 bg-sky-500/12 text-sky-100',
  tileDisabled: 'opacity-30',
  tileIcon: 'h-3.5 w-3.5 shrink-0 opacity-90',
  /** Unified popover sheet for formation command actions. */
  commandSheet:
    'space-y-0 rounded-lg border border-slate-700/25 bg-slate-950/50 p-2 ring-1 ring-slate-800/40',
  commandSheetHeader: 'mb-2 flex items-center justify-between gap-2',
  commandSheetTitle: 'text-[10px] font-medium tracking-tight text-slate-300',
  commandSection: 'space-y-1',
  commandSectionLabel: 'text-[9px] font-medium tracking-wide text-slate-600',
  optionChipRow: 'flex flex-wrap gap-1',
  optionChip:
    'rounded-md border px-2 py-1 text-[10px] font-medium transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-40',
  optionChipActive: 'border-sky-500/35 bg-sky-500/10 text-sky-100',
  optionChipIdle:
    'border-slate-700/20 bg-slate-800/15 text-slate-500 hover:border-slate-600/30 hover:bg-slate-800/35 hover:text-slate-300',
  detailPanel: 'space-y-2 rounded-lg border border-slate-700/20 bg-slate-950/30 px-2 py-2',
  confirmBtn:
    'w-full rounded-lg border border-sky-500/30 bg-sky-500/10 py-1.5 text-[10px] font-medium text-sky-100 transition-colors hover:border-sky-500/40 hover:bg-sky-500/16 disabled:cursor-not-allowed disabled:opacity-40',
  listDivide: 'divide-y divide-slate-700/25',
  surface:
    'rounded-lg border border-slate-700/30 bg-slate-900/30',
  roleLeader:
    'rounded-full bg-amber-500/12 px-1.5 py-px text-[9px] font-medium text-amber-300/95 ring-1 ring-amber-500/20',
  roleWingman:
    'rounded-full bg-slate-700/35 px-1.5 py-px text-[9px] font-medium text-slate-400',
  chip:
    'rounded-md border border-slate-700/35 bg-slate-800/35 px-2 py-0.5 font-mono text-[10px] text-sky-300/90 transition-all duration-200 hover:border-sky-500/35 hover:bg-sky-500/10 hover:text-sky-200',
  toggleChip:
    'rounded-md px-2 py-1 text-[10px] font-medium transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-40',
  toggleChipActive: 'bg-sky-500/18 text-sky-100 ring-1 ring-sky-500/35 shadow-sm shadow-sky-950/15',
  toggleChipIdle:
    'bg-slate-800/35 text-slate-400 ring-1 ring-slate-700/35 hover:bg-slate-800/55 hover:text-slate-200',
  formationCard:
    'flex w-full items-center gap-2.5 rounded-lg border px-2.5 py-2 text-left transition-all duration-200',
  formationCardSelected:
    'border-sky-500/40 bg-sky-500/8 shadow-sm shadow-sky-950/20',
  formationCardIdle:
    'border-slate-700/30 bg-slate-900/25 hover:border-slate-600/40 hover:bg-slate-800/30',
} as const;
