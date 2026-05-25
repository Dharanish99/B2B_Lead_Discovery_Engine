import React, { useState, useEffect } from 'react'
import type { KeyboardEvent } from 'react'
import type { Lead } from '../types'
import { ScoreBar } from './ScoreBar'
import { Check, Mail, Phone, ArrowUpDown, ChevronRight } from 'lucide-react'

interface LeadTableProps {
  leads: Lead[]
  onSelectLead: (lead: Lead) => void
}

type SortField = 'company_name' | 'score' | 'sector' | 'confidence'
type SortOrder = 'asc' | 'desc'

export const LeadTable: React.FC<LeadTableProps> = ({ leads, onSelectLead }) => {
  const [sortField, setSortField] = useState<SortField>('score')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')
  const [focusedIndex, setFocusedIndex] = useState<number | null>(null)

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
    } else {
      setSortField(field)
      setSortOrder('desc')
    }
  }

  // Local sorting
  const sortedLeads = [...leads].sort((a, b) => {
    let aVal: any = a[sortField]
    let bVal: any = b[sortField]

    if (sortField === 'company_name') {
      aVal = a.company_name.toLowerCase()
      bVal = b.company_name.toLowerCase()
    } else if (sortField === 'sector') {
      aVal = (a.sector || '').toLowerCase()
      bVal = (b.sector || '').toLowerCase()
    }

    if (aVal < bVal) return sortOrder === 'asc' ? -1 : 1
    if (aVal > bVal) return sortOrder === 'asc' ? 1 : -1
    return 0
  })

  // Keyboard navigation
  const handleKeyDown = (e: KeyboardEvent<HTMLTableSectionElement>) => {
    if (sortedLeads.length === 0) return

    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setFocusedIndex((prev) => {
        if (prev === null) return 0
        return Math.min(prev + 1, sortedLeads.length - 1)
      })
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setFocusedIndex((prev) => {
        if (prev === null || prev === 0) return 0
        return prev - 1
      })
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (focusedIndex !== null) {
        onSelectLead(sortedLeads[focusedIndex])
      }
    }
  }

  // Reset focus when data changes
  useEffect(() => {
    setFocusedIndex(null)
  }, [leads])

  if (sortedLeads.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center p-12 border border-slate-800 rounded-xl bg-slate-900/40 text-center space-y-3">
        <span className="text-slate-500 text-sm">No leads found matching your filters</span>
      </div>
    )
  }

  return (
    <div className="w-full bg-slate-900 border border-slate-800 rounded-xl overflow-hidden shadow-2xl">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm text-slate-300">
          <thead className="bg-slate-950/80 text-xs font-bold uppercase tracking-wider text-slate-400 border-b border-slate-800 select-none">
            <tr>
              <th onClick={() => handleSort('company_name')} className="px-6 py-4 cursor-pointer hover:text-white transition-colors">
                <div className="flex items-center gap-1.5">
                  Company
                  <ArrowUpDown className="h-3.5 w-3.5" />
                </div>
              </th>
              <th onClick={() => handleSort('score')} className="px-6 py-4 cursor-pointer hover:text-white transition-colors w-48">
                <div className="flex items-center gap-1.5">
                  Lead Score
                  <ArrowUpDown className="h-3.5 w-3.5" />
                </div>
              </th>
              <th onClick={() => handleSort('sector')} className="px-6 py-4 cursor-pointer hover:text-white transition-colors">
                <div className="flex items-center gap-1.5">
                  Sector
                  <ArrowUpDown className="h-3.5 w-3.5" />
                </div>
              </th>
              <th onClick={() => handleSort('confidence')} className="px-6 py-4 cursor-pointer hover:text-white transition-colors w-32">
                <div className="flex items-center gap-1.5">
                  Confidence
                  <ArrowUpDown className="h-3.5 w-3.5" />
                </div>
              </th>
              <th className="px-6 py-4 w-32 text-center">CAD Ment.</th>
              <th className="px-6 py-4">Contact</th>
              <th className="px-4 py-4 w-12"></th>
            </tr>
          </thead>
          <tbody
            tabIndex={0}
            onKeyDown={handleKeyDown}
            className="divide-y divide-slate-800/60 focus:outline-none"
          >
            {sortedLeads.map((lead, idx) => {
              const isFocused = focusedIndex === idx
              const hasHighBonus = lead.score >= 8
              
              // Colors maps
              const confColors = {
                high: 'bg-emerald-950/40 text-emerald-400 border border-emerald-900/40',
                medium: 'bg-amber-950/40 text-amber-400 border border-amber-900/40',
                low: 'bg-rose-950/40 text-rose-400 border border-rose-900/40'
              }[lead.confidence] || 'bg-slate-800 text-slate-400'

              return (
                <tr
                  key={lead.id}
                  onClick={() => onSelectLead(lead)}
                  className={`group transition-colors duration-150 cursor-pointer select-none ${
                    isFocused ? 'bg-slate-800/80 text-white' : 'hover:bg-slate-850'
                  } ${hasHighBonus ? 'border-l-4 border-l-emerald-500' : ''}`}
                >
                  <td className="px-6 py-4 font-bold text-white max-w-[200px] truncate">
                    {lead.company_name}
                  </td>
                  <td className="px-6 py-4">
                    <ScoreBar score={lead.score} showLabel={true} />
                  </td>
                  <td className="px-6 py-4 text-xs font-semibold text-slate-400">
                    {lead.sector || 'General Manufacturing'}
                  </td>
                  <td className="px-6 py-4">
                    <span className={`inline-flex px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider ${confColors}`}>
                      {lead.confidence}
                    </span>
                  </td>
                  <td className="px-6 py-4 text-center">
                    {lead.direct_cad_mention ? (
                      <Check className="h-4.5 w-4.5 text-emerald-400 mx-auto" />
                    ) : (
                      <span className="text-slate-600">—</span>
                    )}
                  </td>
                  <td className="px-6 py-4">
                    <div className="flex flex-col gap-0.5 text-xs text-slate-400">
                      {lead.contact_email && (
                        <span className="flex items-center gap-1.5 truncate max-w-[180px] group-hover:text-cyan-400 transition-colors">
                          <Mail className="h-3 w-3 shrink-0 text-cyan-400" />
                          {lead.contact_email}
                        </span>
                      )}
                      {lead.contact_phone && (
                        <span className="flex items-center gap-1.5 truncate">
                          <Phone className="h-3 w-3 shrink-0 text-emerald-400" />
                          {lead.contact_phone}
                        </span>
                      )}
                      {!lead.contact_email && !lead.contact_phone && (
                        <span className="text-slate-600 italic">None found</span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-4 text-center">
                    <ChevronRight className="h-4 w-4 text-slate-600 group-hover:text-slate-400 group-hover:translate-x-0.5 transition-all" />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="p-3 bg-slate-950/60 border-t border-slate-800 text-[11px] text-slate-500 flex justify-between select-none">
        <span>💡 Click columns to sort. Use keyboard Arrow keys & Enter to navigate.</span>
        <span>Lead Count: {leads.length}</span>
      </div>
    </div>
  )
}
