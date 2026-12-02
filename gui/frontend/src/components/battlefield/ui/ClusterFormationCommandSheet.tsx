import type { LucideIcon } from 'lucide-react';
import { X } from 'lucide-react';
import type { ReactNode } from 'react';

import { clusterSidebarUi as ui } from '@/components/battlefield/utils/clusterSidebarStyles';

export function FormationCommandSheet({
  title,
  icon: Icon,
  onClose,
  children,
}: {
  title: string;
  icon: LucideIcon;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <div className={ui.commandSheet}>
      <div className={ui.commandSheetHeader}>
        <div className="flex min-w-0 items-center gap-1.5">
          <Icon className="h-3.5 w-3.5 shrink-0 text-sky-400/75" strokeWidth={1.75} />
          <span className={ui.commandSheetTitle}>{title}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-0.5 text-slate-600 transition-colors hover:bg-slate-800/50 hover:text-slate-400"
          aria-label="关闭"
        >
          <X className="h-3 w-3" />
        </button>
      </div>
      <div className="space-y-2.5">{children}</div>
    </div>
  );
}

export function FormationCommandSection({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className={ui.commandSection}>
      <div className={ui.commandSectionLabel}>{label}</div>
      {children}
    </div>
  );
}

export function FormationOptionChip({
  active,
  disabled,
  onClick,
  children,
}: {
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={`${ui.optionChip} ${active ? ui.optionChipActive : ui.optionChipIdle}`}
    >
      {children}
    </button>
  );
}

export function FormationOptionRow({ children }: { children: ReactNode }) {
  return <div className={ui.optionChipRow}>{children}</div>;
}

export function FormationConfirmButton({
  label,
  disabled,
  onClick,
}: {
  label: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className={ui.confirmBtn}
    >
      {label}
    </button>
  );
}
