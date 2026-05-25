import { create } from 'zustand'
import type { ScrapeJob, Lead, LeadFilters } from '../types'
import { getJob, getLeads } from '../api/client'

interface AppState {
  currentJobId: string | null
  currentJob: ScrapeJob | null
  leads: Lead[]
  totalLeads: number
  isPolling: boolean
  filters: LeadFilters
  selectedLeadId: string | null
  
  setCurrentJob: (job: ScrapeJob) => void
  setLeads: (leads: Lead[], total: number) => void
  setFilters: (filters: Partial<LeadFilters>) => void
  setSelectedLead: (id: string | null) => void
  startPolling: (jobId: string) => void
  stopPolling: () => void
  fetchLeadsForJob: (jobId: string) => Promise<void>
}

let pollInterval: any = null

export const useAppStore = create<AppState>((set, get) => ({
  currentJobId: null,
  currentJob: null,
  leads: [],
  totalLeads: 0,
  isPolling: false,
  filters: {
    min_score: 1,
    confidence: 'all',
  },
  selectedLeadId: null,

  setCurrentJob: (job) => set({ currentJob: job, currentJobId: job.id }),
  
  setLeads: (leads, total) => set({ leads, totalLeads: total }),
  
  setFilters: (newFilters) => {
    set((state) => ({
      filters: { ...state.filters, ...newFilters },
    }))
    // Refetch leads with updated filters if we have an active job
    const jobId = get().currentJobId
    if (jobId && get().currentJob?.status === 'done') {
      get().fetchLeadsForJob(jobId)
    }
  },

  setSelectedLead: (id) => set({ selectedLeadId: id }),

  fetchLeadsForJob: async (jobId) => {
    try {
      const response = await getLeads(jobId, get().filters)
      set({ leads: response.leads, totalLeads: response.total })
    } catch (error) {
      console.error('Failed to fetch leads for job:', error)
    }
  },

  startPolling: (jobId) => {
    // Prevent double polling
    if (pollInterval) {
      clearInterval(pollInterval)
    }

    set({ currentJobId: jobId, isPolling: true })

    const poll = async () => {
      try {
        const job = await getJob(jobId)
        set({ currentJob: job })

        // Check if finished
        if (job.status === 'done' || job.status === 'failed') {
          get().stopPolling()
          if (job.status === 'done') {
            await get().fetchLeadsForJob(jobId)
          }
        }
      } catch (error) {
        console.error('Error during job polling:', error)
        get().stopPolling()
      }
    }

    // Run first immediately, then set interval
    poll()
    pollInterval = setInterval(poll, 3000)
  },

  stopPolling: () => {
    if (pollInterval) {
      clearInterval(pollInterval)
      pollInterval = null
    }
    set({ isPolling: false })
  },
}))
