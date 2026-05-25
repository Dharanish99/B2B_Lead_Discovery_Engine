import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { URLInputForm } from '../components/URLInputForm'
import { StatusBadge } from '../components/StatusBadge'
import { Search, History, Clock, ArrowRight, Compass, Cpu } from 'lucide-react'
import { useAppStore } from '../store/useAppStore'

interface RecentJobItem {
  id: string
  url: string
  product: string
  date: string
  status: string
}

export const HomePage: React.FC = () => {
  const navigate = useNavigate()
  const startPolling = useAppStore((state) => state.startPolling)
  const [recentJobs, setRecentJobs] = useState<RecentJobItem[]>([])

  useEffect(() => {
    const list = JSON.parse(localStorage.getItem('recent_jobs') || '[]')
    setRecentJobs(list)
  }, [])

  const handleRecentClick = (job: RecentJobItem) => {
    // If it's still running, start polling inside store
    if (job.status !== 'done' && job.status !== 'failed') {
      startPolling(job.id)
    }
    navigate(`/results/${job.id}`)
  }

  return (
    <div className="min-h-screen bg-slate-950 flex flex-col">
      {/* Top Navbar */}
      <nav className="border-b border-slate-900 bg-slate-950/80 backdrop-blur-md sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-4 flex justify-between items-center">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-gradient-to-tr from-cyan-500 to-purple-600 flex items-center justify-center shadow-lg">
              <Search className="h-5 w-5 text-white" />
            </div>
            <span className="text-lg font-black tracking-tight text-white uppercase">
              Lead Discovery <span className="text-cyan-400">Engine</span>
            </span>
          </div>
          <span className="text-xs text-slate-500 font-semibold uppercase tracking-wider hidden md:inline-block">
            SolidWorks AI Qualifier • Phase 5 v1.0
          </span>
        </div>
      </nav>

      {/* Main Container */}
      <main className="flex-1 max-w-7xl mx-auto px-6 py-16 w-full flex flex-col gap-16 justify-center items-center">
        {/* Hero Section */}
        <div className="text-center space-y-4 max-w-3xl">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded bg-slate-900 border border-slate-800 text-xs font-semibold text-slate-400 select-none">
            <Compass className="h-3.5 w-3.5 text-cyan-400" />
            Empowered with Groq Llama 3.3 70B & Deep Playwright Scrapers
          </div>
          <h1 className="text-4xl md:text-5xl font-extrabold tracking-tight text-white leading-tight">
            Find <span className="bg-gradient-to-r from-cyan-400 via-sky-400 to-purple-400 bg-clip-text text-transparent">SolidWorks Prospects</span> Automatically
          </h1>
          <p className="text-base text-slate-400 max-w-xl mx-auto leading-relaxed">
            Ingest corporate websites, crawl internal pathways, extract manufacturing/design signals, and grade purchase intents.
          </p>
        </div>

        {/* Submission Card Form */}
        <URLInputForm />

        {/* Recent Jobs History list */}
        {recentJobs.length > 0 && (
          <div className="w-full max-w-2xl space-y-4">
            <div className="flex items-center gap-2 pb-2 border-b border-slate-900">
              <History className="h-4.5 w-4.5 text-slate-500" />
              <h3 className="text-xs font-bold text-slate-400 uppercase tracking-widest select-none">
                Recently Checked Prospects
              </h3>
            </div>
            
            <div className="grid grid-cols-1 gap-2.5">
              {recentJobs.map((job) => (
                <div
                  key={job.id}
                  onClick={() => handleRecentClick(job)}
                  className="group flex justify-between items-center p-4 rounded-xl bg-slate-900/40 border border-slate-900 hover:border-slate-800 hover:bg-slate-900/60 transition-all duration-200 cursor-pointer select-none"
                >
                  <div className="space-y-1 truncate pr-4">
                    <div className="text-sm font-bold text-white group-hover:text-cyan-400 transition-colors truncate">
                      {job.url}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-slate-500">
                      <span className="flex items-center gap-1">
                        <Clock className="h-3 w-3" />
                        {new Date(job.date).toLocaleDateString()}
                      </span>
                      <span className="flex items-center gap-1">
                        <Cpu className="h-3 w-3 text-slate-600" />
                        Target: {job.product || 'SolidWorks'}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-3 shrink-0">
                    <StatusBadge status={job.status} />
                    <ArrowRight className="h-4 w-4 text-slate-600 group-hover:text-slate-400 group-hover:translate-x-0.5 transition-all" />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-slate-950 py-6 bg-slate-950/20 text-center text-xs text-slate-600 select-none">
        Lead Discovery Engine • Ingesting reachability & LLM qualifying leads.
      </footer>
    </div>
  )
}
