import React from 'react'

type JobStatus =
  | 'pending'
  | 'detecting'
  | 'searching'
  | 'harvesting'
  | 'filtering'
  | 'scraping'
  | 'extracting'
  | 'scoring'
  | 'done'
  | 'failed'
  | string

interface StatusBadgeProps {
  status: JobStatus
}

const ACTIVE_STATUSES = new Set([
  'detecting', 'searching', 'harvesting', 'filtering',
  'scraping', 'extracting', 'scoring',
])

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status }) => {
  let bgClass = 'bg-slate-800 text-slate-400'
  let label = status.toUpperCase()
  const isActive = ACTIVE_STATUSES.has(status)

  switch (status) {
    case 'pending':
      bgClass = 'bg-slate-800 text-slate-400 border border-slate-700'
      label = 'QUEUED'
      break
    // ── New platform-mode stages ──────────────────────────────────────────
    case 'detecting':
      bgClass = 'bg-violet-950/80 text-violet-400 border border-violet-900/50'
      label = 'DETECTING'
      break
    case 'searching':
      bgClass = 'bg-indigo-950/80 text-indigo-400 border border-indigo-900/50'
      label = 'SEARCHING'
      break
    case 'harvesting':
      bgClass = 'bg-amber-950/80 text-amber-400 border border-amber-900/50'
      label = 'HARVESTING'
      break
    case 'filtering':
      bgClass = 'bg-orange-950/80 text-orange-400 border border-orange-900/50'
      label = 'FILTERING'
      break
    // ── Original stages ───────────────────────────────────────────────────
    case 'scraping':
      bgClass = 'bg-blue-950/80 text-blue-400 border border-blue-900/50'
      label = 'SCRAPING'
      break
    case 'extracting':
      bgClass = 'bg-sky-950/80 text-sky-400 border border-sky-900/50'
      label = 'EXTRACTING'
      break
    case 'scoring':
      bgClass = 'bg-purple-950/80 text-purple-400 border border-purple-900/50'
      label = 'AI SCORING'
      break
    case 'done':
      bgClass = 'bg-emerald-950/80 text-emerald-400 border border-emerald-900/50'
      label = 'COMPLETE'
      break
    case 'failed':
      bgClass = 'bg-rose-950/80 text-rose-400 border border-rose-900/50'
      label = 'FAILED'
      break
    default:
      bgClass = 'bg-slate-800 text-slate-400'
      label = status.toUpperCase()
  }

  return (
    <span
      className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold uppercase tracking-wider ${bgClass} ${isActive ? 'animate-pulse' : ''}`}
    >
      {isActive && (
        <span className="h-1.5 w-1.5 rounded-full bg-current mr-1.5 animate-ping" />
      )}
      {label}
    </span>
  )
}
