import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

type SystemPageHeaderProps = {
  icon: LucideIcon
  title: string
  subtitle: string
  actions?: ReactNode
}

/** 系统管理各子页统一页头 */
export function SystemPageHeader({
  icon: Icon,
  title,
  subtitle,
  actions,
}: SystemPageHeaderProps) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div className="flex items-center gap-3">
        <Icon className="h-6 w-6 text-cyan-400" />
        <div>
          <h1 className="text-xl font-semibold text-slate-100">{title}</h1>
          <p className="text-sm text-slate-500">{subtitle}</p>
        </div>
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  )
}

export default SystemPageHeader
