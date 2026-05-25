import React, { useState } from 'react'
import type { Lead } from '../types'
import { ScoreBar } from './ScoreBar'
import { EvidenceList } from './EvidenceList'
import { Mail, Phone, MapPin, Link2, ExternalLink, ChevronDown, ChevronUp, Layers, Briefcase, Building2 } from 'lucide-react'

interface LeadCardProps {
  lead: Lead
  expanded?: boolean
  onExpand?: () => void
}

export const LeadCard: React.FC<LeadCardProps> = ({ lead, expanded = false, onExpand }) => {
  const [localExpanded, setLocalExpanded] = useState(expanded)
  const [pagesOpen, setPagesOpen] = useState(false)

  const isExpanded = onExpand ? expanded : localExpanded
  const toggleExpand = () => {
    if (onExpand) {
      onExpand()
    } else {
      setLocalExpanded(!localExpanded)
    }
  }

  // Confidence color maps
  const confidenceColor = {
    high: 'bg-emerald-950/80 text-emerald-400 border-emerald-900/50',
    medium: 'bg-amber-950/80 text-amber-400 border-amber-900/50',
    low: 'bg-rose-950/80 text-rose-400 border-rose-900/50',
  }[lead.confidence] || 'bg-slate-800 text-slate-400 border-slate-700'

  return (
    <div className="w-full bg-slate-900 border border-slate-800 rounded-2xl p-6 hover:border-slate-700 transition-all duration-300 shadow-xl space-y-6">
      {/* Header Info */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-xl font-bold text-white tracking-tight">{lead.company_name}</h2>
            <span className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider border ${confidenceColor}`}>
              {lead.confidence} CONFIDENCE
            </span>
            <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-cyan-950/80 text-cyan-400 border border-cyan-900/50">
              {lead.sector || 'General Manufacturing'}
            </span>
            {lead.source_platform && lead.source_platform !== 'direct' && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-amber-950/60 text-amber-400 border border-amber-900/50">
                <Building2 className="h-2.5 w-2.5" />
                via {lead.source_platform}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
            {lead.contact_email && (
              <span className="flex items-center gap-1">
                <Mail className="h-3.5 w-3.5 text-cyan-400" />
                {lead.contact_email}
              </span>
            )}
            {lead.contact_phone && (
              <span className="flex items-center gap-1">
                <Phone className="h-3.5 w-3.5 text-emerald-400" />
                {lead.contact_phone}
              </span>
            )}
            {lead.contact_address && (
              <span className="flex items-center gap-1 max-w-xs truncate">
                <MapPin className="h-3.5 w-3.5 text-rose-400" />
                {lead.contact_address}
              </span>
            )}
          </div>
        </div>

        {/* Score Bar Section */}
        <div className="w-full md:w-56 shrink-0 bg-slate-950/40 p-3 rounded-lg border border-slate-800/80">
          <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
            SolidWorks Lead Score
          </span>
          <ScoreBar score={lead.score} />
        </div>
      </div>

      {/* Direct Solidworks green mention check */}
      {lead.direct_cad_mention && (
        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded bg-emerald-950/40 border border-emerald-900/40 text-emerald-400 text-xs font-semibold">
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-ping" />
          Direct SolidWorks / Dassault Mention Discovered
        </div>
      )}

      {/* Expand trigger button */}
      <div className="flex justify-between items-center pt-2 border-t border-slate-800/50">
        <a
          href={lead.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-400 hover:text-cyan-300 transition-colors"
        >
          <ExternalLink className="h-3.5 w-3.5" />
          Visit {lead.domain}
        </a>

        <button
          onClick={toggleExpand}
          className="inline-flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-slate-400 hover:text-white transition-colors cursor-pointer"
        >
          {isExpanded ? (
            <>
              Hide Evidence
              <ChevronUp className="h-4 w-4" />
            </>
          ) : (
            <>
              View Evidence
              <ChevronDown className="h-4 w-4" />
            </>
          )}
        </button>
      </div>

      {/* Expanded Content Area */}
      {isExpanded && (
        <div className="space-y-6 pt-4 border-t border-slate-800 animate-fadeIn">
          {/* AI Reasoning */}
          {lead.reasoning && (
            <div className="space-y-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block">
                AI Target Prospect Qualification
              </span>
              <p className="text-sm italic leading-relaxed text-slate-300 bg-slate-950/30 p-4 rounded-xl border border-slate-850">
                "{lead.reasoning}"
              </p>
            </div>
          )}

          {/* Evidence Quotes */}
          <div className="space-y-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block">
              Extracted Page Evidence
            </span>
            <EvidenceList evidence={lead.evidence} />
          </div>

          {/* CAD tools & Job roles found */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* CAD Tools */}
            <div className="p-4 bg-slate-950/30 border border-slate-850 rounded-xl space-y-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1">
                <Layers className="h-3.5 w-3.5 text-cyan-400" />
                CAD Tech Stack Discovered
              </span>
              <div className="flex flex-wrap gap-1.5">
                {lead.cad_tools_found && lead.cad_tools_found.length > 0 ? (
                  lead.cad_tools_found.map((tool, i) => (
                    <span key={i} className="px-2.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-xs font-semibold uppercase">
                      {tool}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-slate-500 italic">No CAD tools declared in content</span>
                )}
              </div>
            </div>

            {/* Job Roles */}
            <div className="p-4 bg-slate-950/30 border border-slate-850 rounded-xl space-y-2">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1">
                <Briefcase className="h-3.5 w-3.5 text-purple-400" />
                Discovered Design Job Openings
              </span>
              <div className="flex flex-wrap gap-1.5">
                {lead.job_roles_found && lead.job_roles_found.length > 0 ? (
                  lead.job_roles_found.map((role, i) => (
                    <span key={i} className="px-2.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-xs font-semibold">
                      {role}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-slate-500 italic">No CAD recruitment markers detected</span>
                )}
              </div>
            </div>
          </div>

          {/* Scraped Pages List */}
          {lead.pages_scraped && lead.pages_scraped.length > 0 && (
            <div className="space-y-2">
              <button
                onClick={() => setPagesOpen(!pagesOpen)}
                className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-slate-500 hover:text-slate-300 transition-colors cursor-pointer"
              >
                {pagesOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                Show Crawled Page Indexes ({lead.pages_scraped.length})
              </button>
              
              {pagesOpen && (
                <div className="p-3.5 bg-slate-950/50 border border-slate-850 rounded-lg max-h-40 overflow-y-auto space-y-1.5 text-xs">
                  {lead.pages_scraped.map((url, i) => (
                    <a
                      key={i}
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-1.5 text-slate-400 hover:text-cyan-400 truncate hover:underline"
                    >
                      <Link2 className="h-3 w-3 shrink-0" />
                      {url}
                    </a>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
