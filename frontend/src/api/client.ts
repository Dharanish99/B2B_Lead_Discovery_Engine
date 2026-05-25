import axios from 'axios'
import type { ScrapeJob, Lead, LeadsResponse, LeadFilters, PlatformDetectResult } from '../types'

const API_BASE_URL = 'http://localhost:8000/api/v1'

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

export async function detectPlatform(url: string): Promise<PlatformDetectResult> {
  const response = await api.post('/jobs/detect-platform', { url })
  return response.data
}

export async function submitJob(
  url: string,
  product: string,
  location: string = 'Coimbatore',
  maxResults: number = 20,
): Promise<{ job_id: string; status: string; input_mode: string; platform_detected: string | null }> {
  const response = await api.post('/jobs', {
    url,
    product,
    location,
    max_results: maxResults,
  })
  return response.data
}

export async function getJob(jobId: string): Promise<ScrapeJob> {
  const response = await api.get(`/jobs/${jobId}`)
  return response.data
}

export async function getLeads(jobId: string, filters: LeadFilters = {}): Promise<LeadsResponse> {
  const response = await api.get(`/jobs/${jobId}/leads`, {
    params: {
      min_score: filters.min_score,
      confidence: filters.confidence && filters.confidence !== 'all' ? filters.confidence : undefined,
      source_platform: filters.source_platform && filters.source_platform !== 'all' ? filters.source_platform : undefined,
      limit: filters.limit ?? 50,
      offset: filters.offset ?? 0,
    },
  })
  const data = response.data
  if (Array.isArray(data)) {
    return { leads: data, total: data.length }
  }
  return {
    leads: data.leads ?? [],
    total: data.total ?? (data.leads ? data.leads.length : 0),
  }
}

export async function getLead(leadId: string): Promise<Lead> {
  const response = await api.get(`/leads/${leadId}`)
  return response.data
}

export async function exportLeads(jobId: string, format: 'csv' | 'json'): Promise<void> {
  const response = await api.get(`/jobs/${jobId}/export`, {
    params: { format },
    responseType: 'blob',
  })

  const blob = new Blob([response.data], {
    type: format === 'csv' ? 'text/csv' : 'application/json',
  })
  const url = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', `leads_${jobId}_${new Date().toISOString().split('T')[0]}.${format}`)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  window.URL.revokeObjectURL(url)
}
