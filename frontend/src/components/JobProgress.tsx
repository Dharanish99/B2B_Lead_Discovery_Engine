import React from 'react'
import type { ScrapeJob } from '../types'
import { CheckCircle2, Loader2, Globe, FileSearch, Sparkles, ScanSearch, Search, Database, Filter } from 'lucide-react'

interface JobProgressProps {
  job: ScrapeJob
}

export const JobProgress: React.FC<JobProgressProps> = ({ job }) => {
  const { status, progress, progress_message, total_pages_scraped, input_mode, platform_key } = job

  const isPlatformMode = input_mode === 'platform_search'

  // Step definitions vary based on mode
  const platformSteps = [
    { key: 'detecting',  label: 'Detect URL',        icon: ScanSearch,    stages: ['pending', 'detecting'] },
    { key: 'searching',  label: 'Build Queries',      icon: Search,        stages: ['searching'] },
    { key: 'harvesting', label: 'Harvest Companies',  icon: Database,      stages: ['harvesting'] },
    { key: 'filtering',  label: 'AI Pre-Filter',      icon: Filter,        stages: ['filtering'] },
    { key: 'scraping',   label: 'Deep Scrape Each',   icon: Globe,         stages: ['scraping'] },
    { key: 'extracting', label: 'Extract Signals',    icon: FileSearch,    stages: ['extracting'] },
    { key: 'scoring',    label: 'AI Score',           icon: Sparkles,      stages: ['scoring'] },
    { key: 'done',       label: 'Complete',           icon: CheckCircle2,  stages: ['done'] },
  ]

  const directSteps = [
    { key: 'scraping',   label: 'Scraping Pages',             icon: Globe,         stages: ['pending', 'detecting', 'scraping'] },
    { key: 'extracting', label: 'Extracting Signals',         icon: FileSearch,    stages: ['extracting'] },
    { key: 'scoring',    label: 'AI Scoring with Llama 3.3',  icon: Sparkles,      stages: ['scoring'] },
    { key: 'done',       label: 'Complete',                   icon: CheckCircle2,  stages: ['done'] },
  ]

  const steps = isPlatformMode ? platformSteps : directSteps

  const getStepStatus = (_stepStages: string[], stepKey: string) => {
    if (status === 'failed') return 'failed'
    if (status === 'done') return 'completed'

    const currentIdx = steps.findIndex((s) => s.stages.includes(status))
    const stepIdx = steps.findIndex((s) => s.key === stepKey)

    if (stepIdx < currentIdx) return 'completed'
    if (stepIdx === currentIdx) return 'active'
    return 'upcoming'
  }

  const gridCols = isPlatformMode ? 'grid-cols-4 lg:grid-cols-8' : 'grid-cols-4'

  return (
    <div className="w-full max-w-4xl mx-auto p-8 rounded-2xl bg-slate-900 border border-slate-800 shadow-2xl space-y-8">
      <div className="text-center space-y-2">
        <h2 className="text-2xl font-bold tracking-tight bg-gradient-to-r from-cyan-400 via-sky-400 to-purple-400 bg-clip-text text-transparent">
          {isPlatformMode
            ? `Discovering Leads via ${platform_key ?? 'Platform'}`
            : 'Analyzing Prospect Target Site'}
        </h2>
        <p className="text-sm text-slate-400 max-w-lg mx-auto">
          {urlDisplay(job.url)}
        </p>
        {isPlatformMode && job.companies_harvested > 0 && (
          <div className="inline-flex items-center gap-3 text-xs text-slate-400 bg-slate-800/60 px-4 py-2 rounded-full border border-slate-700/50">
            <span className="text-amber-400 font-semibold">{job.companies_harvested} harvested</span>
            <span className="text-slate-600">•</span>
            <span className="text-orange-400 font-semibold">{job.companies_pre_filtered_out} filtered out</span>
          </div>
        )}
      </div>

      {/* Progress Bar */}
      <div className="space-y-2">
        <div className="flex justify-between text-xs font-semibold text-slate-400">
          <span>Pipeline State Progress</span>
          <span>{progress}%</span>
        </div>
        <div className="h-3 w-full bg-slate-950 rounded-full overflow-hidden border border-slate-800">
          <div
            style={{ width: `${progress}%` }}
            className="h-full bg-gradient-to-r from-cyan-500 via-sky-500 to-purple-500 rounded-full transition-all duration-500 ease-out"
          />
        </div>
        <div className="flex justify-between items-center text-xs text-slate-500">
          <span>{progress_message || 'Initializing worker pipeline...'}</span>
          {!isPlatformMode && (
            <span className="font-semibold text-slate-400">
              Pages Scraped: {total_pages_scraped}
            </span>
          )}
        </div>
      </div>

      {/* Steps indicators */}
      <div className={`grid ${gridCols} gap-3 pt-4 border-t border-slate-800/60`}>
        {steps.map((step) => {
          const stepStatus = getStepStatus(step.stages, step.key)
          const StepIcon = step.icon

          let textClass = 'text-slate-500'
          let ringClass = 'bg-slate-950 border-slate-800 text-slate-500'

          if (stepStatus === 'completed') {
            textClass = 'text-emerald-400 font-semibold'
            ringClass = 'bg-emerald-950 border-emerald-500 text-emerald-400'
          } else if (stepStatus === 'active') {
            textClass = 'text-cyan-400 font-semibold'
            ringClass = 'bg-cyan-950 border-cyan-500 text-cyan-400'
          }

          return (
            <div key={step.key} className="flex flex-col items-center text-center space-y-2">
              <div className={`flex items-center justify-center h-9 w-9 rounded-full border-2 transition-all duration-300 ${ringClass}`}>
                {stepStatus === 'active' && step.key !== 'done' ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <StepIcon className="h-4 w-4" />
                )}
              </div>
              <span className={`text-[10px] leading-tight select-none text-center ${textClass}`}>
                {step.label}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function urlDisplay(url: string) {
  try {
    const p = new URL(url)
    return p.hostname + p.pathname
  } catch {
    return url
  }
}
