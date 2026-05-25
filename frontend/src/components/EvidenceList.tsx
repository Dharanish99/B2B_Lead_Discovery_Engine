import React from 'react'
import { Quote } from 'lucide-react'

interface EvidenceListProps {
  evidence: string[]
}

export const EvidenceList: React.FC<EvidenceListProps> = ({ evidence }) => {
  if (!evidence || evidence.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center p-6 border border-dashed border-slate-800 rounded-lg text-slate-500 text-sm">
        No evidence extracted
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {evidence.map((quote, idx) => (
        <div
          key={idx}
          className="flex gap-3 p-3.5 bg-slate-950/45 border-l-4 border-cyan-500 rounded-r-lg text-slate-300 text-sm font-serif"
        >
          <Quote className="h-4 w-4 text-cyan-400 shrink-0 mt-0.5" />
          <blockquote className="italic leading-relaxed">
            "{quote}"
          </blockquote>
        </div>
      ))}
    </div>
  )
}
