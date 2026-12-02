/**
 * 场景编辑器共享 UI 组件
 * InputField / ToggleCheckbox / FeatureToggle / DetailPanel
 */

const colorMap: Record<string, { border: string; bg: string; text: string; ring: string }> = {
  blue:   { border: 'border-blue-500/30',   bg: 'bg-slate-800', text: 'text-blue-400',   ring: 'focus:ring-blue-500/30 focus:border-blue-400' },
  gray:   { border: 'border-slate-600',   bg: 'bg-slate-800',    text: 'text-slate-300',   ring: 'focus:ring-slate-500/30 focus:border-slate-400' },
  orange: { border: 'border-orange-500/30', bg: 'bg-slate-800', text: 'text-orange-400', ring: 'focus:ring-orange-500/30 focus:border-orange-400' },
  green:  { border: 'border-green-500/30',  bg: 'bg-slate-800', text: 'text-green-400',  ring: 'focus:ring-green-500/30 focus:border-green-400' },
  indigo: { border: 'border-indigo-500/30', bg: 'bg-slate-800', text: 'text-indigo-400', ring: 'focus:ring-indigo-500/30 focus:border-indigo-400' },
  pink:   { border: 'border-pink-500/30',   bg: 'bg-slate-800', text: 'text-pink-400',   ring: 'focus:ring-pink-500/30 focus:border-pink-400' },
  red:    { border: 'border-red-500/30',    bg: 'bg-slate-800', text: 'text-red-400',    ring: 'focus:ring-red-500/30 focus:border-red-400' },
  amber:  { border: 'border-amber-500/30',  bg: 'bg-slate-800', text: 'text-amber-400',  ring: 'focus:ring-amber-500/30 focus:border-amber-400' },
  purple: { border: 'border-purple-500/30', bg: 'bg-slate-800', text: 'text-purple-400', ring: 'focus:ring-purple-500/30 focus:border-purple-400' },
  emerald: { border: 'border-emerald-500/30', bg: 'bg-slate-800', text: 'text-emerald-400', ring: 'focus:ring-emerald-500/30 focus:border-emerald-400' },
  teal:   { border: 'border-teal-500/30',   bg: 'bg-slate-800', text: 'text-teal-400',   ring: 'focus:ring-teal-500/30 focus:border-teal-400' },
  cyan:   { border: 'border-cyan-500/30',   bg: 'bg-slate-800', text: 'text-cyan-400',   ring: 'focus:ring-cyan-500/30 focus:border-cyan-400' },
  violet: { border: 'border-violet-500/30', bg: 'bg-slate-800', text: 'text-violet-400', ring: 'focus:ring-violet-500/30 focus:border-violet-400' },
  rose:   { border: 'border-rose-500/30',   bg: 'bg-slate-800', text: 'text-rose-400',   ring: 'focus:ring-rose-500/30 focus:border-rose-400' },
}

export function InputField({ label, value, onChange, color = 'gray', step, small }: {
  label: string; value: number | string; onChange: (v: string) => void
  color?: string; step?: string; small?: boolean
}) {
  const c = colorMap[color] || colorMap.gray
  return (
    <div>
      <label className={`block text-xs font-medium ${c.text} mb-1`}>{label}</label>
      <input type="number" step={step} value={value}
        onChange={e => onChange(e.target.value)}
        className={`w-full ${small ? 'px-2 py-1.5 text-sm' : 'px-3 py-2'} border ${c.border} rounded-lg ${c.bg} text-slate-200 ${c.ring} transition-all outline-none`}
      />
    </div>
  )
}

export function ToggleCheckbox({ checked, onChange, label, color = 'gray', small, disabled = false }: {
  checked: boolean; onChange: (v: boolean) => void; label: string
  color?: string; small?: boolean; disabled?: boolean
}) {
  const c = colorMap[color] || colorMap.gray
  return (
    <label className={`flex items-center gap-2 ${disabled ? 'cursor-not-allowed opacity-70' : 'cursor-pointer'}`}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={e => onChange(e.target.checked)}
        className={`${small ? 'w-3.5 h-3.5' : 'w-4 h-4'} rounded ${c.border}`} />
      <span className={`${small ? 'text-xs' : 'text-sm'} font-medium ${c.text}`}>{label}</span>
    </label>
  )
}

export function FeatureToggle({ label, sub, checked, onChange }: {
  label: string; sub: string; checked: boolean; onChange: (v: boolean) => void
}) {
  return (
    <label className="flex items-center gap-2 p-3 bg-slate-800 rounded-lg border border-purple-500/30 cursor-pointer hover:bg-slate-700 transition-colors">
      <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)}
        className="w-4 h-4 rounded border-purple-500 text-purple-500 bg-slate-800" />
      <div>
        <span className="text-xs font-medium text-slate-200">{label}</span>
        <p className="text-xs text-slate-400">{sub}</p>
      </div>
    </label>
  )
}

export function DetailPanel({ title, borderColor, children, className }: {
  title: string; borderColor: string; children: React.ReactNode; className?: string
}) {
  const borderClass = `border-${borderColor}-500/30`
  const textClass = `text-${borderColor}-400`
  return (
    <div className={`p-4 bg-slate-800/60 rounded-lg border ${borderClass} ${className || ''}`}>
      <h5 className={`text-sm font-semibold ${textClass} mb-3`}>{title}</h5>
      {children}
    </div>
  )
}
