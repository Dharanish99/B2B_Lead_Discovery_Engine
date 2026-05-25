import React, { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useAppStore } from '../store/useAppStore'
import { JobProgress } from '../components/JobProgress'
import { FilterPanel } from '../components/FilterPanel'
import { LeadTable } from '../components/LeadTable'
import { LeadCard } from '../components/LeadCard'
import { ExportButton } from '../components/ExportButton'
import { ArrowLeft, AlertCircle, X, Award, ShieldCheck, Flame } from 'lucide-react'

export const ResultsPage: React.FC = () => {
  const { jobId } = useParams<{ jobId: string }>()
  const navigate = useNavigate()
  const {
    currentJob,
    leads,
    startPolling,
    stopPolling,
  } = useAppStore()

  const [activeDetailsLead, setActiveDetailsLead] = useState<any | null>(null)

  useEffect(() => {
    if (jobId) {
      startPolling(jobId)
    }
    return () => {
      stopPolling()
    }
  }, [jobId])

  // Aggregate stats from matching leads
  const totalLeadsCount = leads.length
  const topScore = leads.length > 0 ? Math.max(...leads.map((l) => l.score)) : 0
  const highConfidenceCount = leads.filter((l) => l.confidence === 'high').length

  const handleBack = () => {
    stopPolling()
    navigate('/')
  }

  const handleSelectLead = (lead: any) => {
    setActiveDetailsLead(lead)
  }

  const handleCloseDialog = () => {
    setActiveDetailsLead(null)
  }

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col">
      {/* Top Navbar */}
      <nav className="border-b border-slate-900 bg-slate-950/80 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4 flex justify-between items-center">
          <button
            onClick={handleBack}
            className="inline-flex items-center gap-2 text-sm font-semibold text-slate-400 hover:text-white transition-colors cursor-pointer"
          >
            <ArrowLeft className="h-4.5 w-4.5" />
            New Search
          </button>
          
          <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider hidden md:inline-block">
            Qualification Dashboard
          </span>
        </div>
      </nav>

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl mx-auto px-6 py-10 w-full flex flex-col gap-6">
        
        {/* If Active Polling / In Progress */}
        {currentJob && currentJob.status !== 'done' && currentJob.status !== 'failed' && (
          <div className="flex-1 flex items-center justify-center py-16">
            <JobProgress job={currentJob} />
          </div>
        )}

        {/* If Scrape Job Failed */}
        {currentJob && currentJob.status === 'failed' && (
          <div className="max-w-md mx-auto p-8 rounded-2xl bg-rose-950/20 border border-rose-900/50 text-center space-y-6 shadow-2xl my-12">
            <div className="h-12 w-12 rounded-full bg-rose-900/30 flex items-center justify-center mx-auto border border-rose-800/50">
              <AlertCircle className="h-6 w-6 text-rose-400" />
            </div>
            <div className="space-y-2">
              <h3 className="text-lg font-bold text-white">Crawling Qualification Failed</h3>
              <p className="text-sm text-slate-400">
                {currentJob.error_message || 'Target host is blocking automated crawlers or failed reachability syntax check.'}
              </p>
            </div>
            <button
              onClick={handleBack}
              className="inline-flex items-center gap-2 px-6 py-2.5 bg-rose-600 hover:bg-rose-500 text-white rounded-lg text-sm font-semibold transition-all shadow-md cursor-pointer"
            >
              Try Again
            </button>
          </div>
        )}

        {/* If Done (Ready results grid) */}
        {currentJob && currentJob.status === 'done' && (
          <div className="space-y-6">
            
            {/* Top Dashboard stats bar */}
            <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 p-4 rounded-xl bg-slate-900 border border-slate-800 shadow-lg">
              <div className="flex flex-wrap items-center gap-6 text-sm text-slate-300">
                <span className="flex items-center gap-2">
                  <Award className="h-4.5 w-4.5 text-cyan-400" />
                  <strong className="text-white font-bold">{totalLeadsCount}</strong> Leads Qualified
                </span>
                <span className="flex items-center gap-2">
                  <Flame className="h-4.5 w-4.5 text-orange-400" />
                  Top Score:{' '}
                  <strong className="text-white font-bold">{topScore.toFixed(1)}/10</strong>
                </span>
                <span className="flex items-center gap-2">
                  <ShieldCheck className="h-4.5 w-4.5 text-emerald-400" />
                  High Confidence:{' '}
                  <strong className="text-white font-bold">{highConfidenceCount}</strong>
                </span>
              </div>

              {/* Download / Export dropdown */}
              <ExportButton jobId={currentJob.id} />
            </div>

            {/* Split layout: Sidebar Filter + Results Leads Grid */}
            <div className="grid grid-cols-1 md:grid-cols-[280px_1fr] gap-6 items-start">
              <aside className="w-full md:sticky md:top-24">
                <FilterPanel />
              </aside>

              <div className="w-full">
                <LeadTable leads={leads} onSelectLead={handleSelectLead} />
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Leads expanded Dialog Overlay Modal Sheet */}
      {activeDetailsLead && (
        <div className="fixed inset-0 bg-slate-950/80 backdrop-blur-sm z-50 flex items-center justify-center p-4 overflow-y-auto">
          <div className="relative w-full max-w-4xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden my-8 animate-zoomIn">
            
            {/* Top close button overlay header */}
            <div className="flex justify-between items-center px-6 py-4 border-b border-slate-800 bg-slate-950/60 sticky top-0 z-10">
              <span className="text-xs font-bold uppercase tracking-widest text-slate-400 select-none">
                Prospect Qualifications Profile
              </span>
              <button
                onClick={handleCloseDialog}
                className="h-8 w-8 rounded-full bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-white flex items-center justify-center transition-colors cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Expander Lead Profile Sheet */}
            <div className="p-6 max-h-[80vh] overflow-y-auto">
              <LeadCard lead={activeDetailsLead} expanded={true} />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
