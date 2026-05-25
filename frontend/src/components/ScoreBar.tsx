import React, { useEffect, useState } from 'react'

interface ScoreBarProps {
  score: number
  showLabel?: boolean
}

export const ScoreBar: React.FC<ScoreBarProps> = ({ score, showLabel = true }) => {
  const [width, setWidth] = useState(0)

  useEffect(() => {
    // Animate from 0 to score-width on first render
    const timer = setTimeout(() => {
      setWidth(Math.max(0, Math.min(score, 10)) * 10)
    }, 100)
    return () => clearTimeout(timer)
  }, [score])

  // Determine color matching ranges
  let colorClass = 'bg-red-500'
  if (score >= 10) {
    colorClass = 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)] animate-pulse'
  } else if (score >= 8) {
    colorClass = 'bg-green-500'
  } else if (score >= 6) {
    colorClass = 'bg-yellow-400 text-slate-900'
  } else if (score >= 4) {
    colorClass = 'bg-amber-500'
  }

  return (
    <div className="flex items-center gap-3 w-full">
      <div className="relative h-2.5 w-full bg-slate-800 rounded-full overflow-hidden">
        <div
          style={{ width: `${width}%` }}
          className={`h-full rounded-full transition-all duration-700 ease-out ${colorClass}`}
        />
      </div>
      {showLabel && (
        <span className="text-xs font-semibold text-slate-300 min-w-[32px] text-right">
          {score.toFixed(1)}/10
        </span>
      )}
    </div>
  )
}
