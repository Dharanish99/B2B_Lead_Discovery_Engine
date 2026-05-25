export interface ScrapeJob {
  id: string
  url: string
  status:
    | 'pending'
    | 'detecting'
    | 'searching'
    | 'harvesting'
    | 'filtering'
    | 'scraping'
    | 'extracting'
    | 'scoring'
    | 'done'
    | 'failed'
  progress: number
  progress_message: string
  total_pages_scraped: number
  created_at: string
  completed_at: string | null
  error_message: string | null
  // Platform search mode fields
  input_mode: 'direct' | 'platform_search'
  platform_key: string | null
  platform_type: string | null
  search_product: string
  search_location: string
  queries_used: string[]
  companies_harvested: number
  companies_pre_filtered_out: number
  summary?: {
    total_leads: number
    top_score: number
    high_confidence_count: number
  }
}

export interface Lead {
  id: string
  job_id: string
  company_name: string
  url: string
  domain: string
  score: number
  confidence: 'high' | 'medium' | 'low'
  sector: string
  reasoning: string
  evidence: string[]
  direct_cad_mention: boolean
  cad_tools_found: string[]
  job_roles_found: string[]
  keyword_score: number
  contact_phone: string | null
  contact_email: string | null
  contact_address: string | null
  pages_scraped: string[]
  source_platform: string
  created_at: string
}

export interface LeadsResponse {
  leads: Lead[]
  total: number
}

export interface LeadFilters {
  min_score?: number
  confidence?: string
  source_platform?: string
  limit?: number
  offset?: number
}

export interface PlatformDetectResult {
  is_platform: boolean
  platform_name: string | null
  platform_type: string   // 'b2b_directory' | 'maps' | 'forum' | 'startup_database' | 'disabled' | 'unknown' | ...
  message: string
}
