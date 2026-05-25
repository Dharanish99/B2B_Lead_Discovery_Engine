import React from 'react'
import { Filter, SlidersHorizontal, ShieldCheck } from 'lucide-react'
import { useAppStore } from '../store/useAppStore'

export const FilterPanel: React.FC = () => {
  const { filters, setFilters, leads, totalLeads } = useAppStore()

  const handleMinScoreChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setFilters({ min_score: parseInt(e.target.value) })
  }

  const handleConfidenceChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setFilters({ confidence: e.target.value })
  }

  return (
    <div className="w-full bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-6 shadow-xl">
      <div className="flex items-center gap-2 pb-4 border-b border-slate-800">
        <Filter className="h-4.5 w-4.5 text-cyan-400" />
        <h3 className="text-sm font-bold text-white uppercase tracking-wider select-none">
          Filter Discovered Leads
        </h3>
      </div>

      {/* Minimum Score Slider */}
      <div className="space-y-3">
        <div className="flex justify-between items-center text-xs font-semibold text-slate-300">
          <span className="flex items-center gap-1.5">
            <SlidersHorizontal className="h-3.5 w-3.5 text-slate-400" />
            Min Lead Score
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-800 font-bold text-cyan-400 border border-slate-700">
            {filters.min_score ?? 1}+
          </span>
        </div>
        <input
          type="range"
          min="1"
          max="10"
          value={filters.min_score ?? 1}
          onChange={handleMinScoreChange}
          className="w-full h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-cyan-500"
        />
        <div className="flex justify-between text-[10px] text-slate-500 font-bold uppercase">
          <span>1 (Low)</span>
          <span>10 (High)</span>
        </div>
      </div>

      {/* Confidence select */}
      <div className="space-y-2">
        <label className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-slate-400" />
          AI Confidence Rating
        </label>
        <select
          value={filters.confidence ?? 'all'}
          onChange={handleConfidenceChange}
          className="w-full px-3 py-2 text-sm bg-slate-950 border border-slate-800 rounded-lg text-slate-200 focus:outline-none focus:ring-1 focus:ring-cyan-500 transition-all"
        >
          <option value="all">All Confidence Levels</option>
          <option value="high">High Confidence Only</option>
          <option value="medium">Medium & High</option>
          <option value="low">Low Confidence</option>
        </select>
      </div>

      {/* Stats Counter */}
      <div className="pt-4 border-t border-slate-800 space-y-2">
        <div className="text-xs text-slate-400 font-medium">
          Showing <span className="text-cyan-400 font-bold">{leads.length}</span> of{' '}
          <span className="text-white font-bold">{totalLeads}</span> leads found
        </div>
      </div>
    </div>
  )
}
