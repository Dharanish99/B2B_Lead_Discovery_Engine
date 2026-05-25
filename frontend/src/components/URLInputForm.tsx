import React, { useState, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Link2, Search, ArrowRight, AlertCircle, Cpu, MapPin, Building2, Globe, Scissors, AlertTriangle } from 'lucide-react'
import { useAppStore } from '../store/useAppStore'
import { submitJob, detectPlatform } from '../api/client'
import type { PlatformDetectResult } from '../types'

// Mirror of the backend clean_url() — strips known tracking params client-side
// so the user sees the cleaned URL before they even submit.
const TRACKING_PARAMS = new Set([
  'srsltid', 'utm_source', 'utm_medium', 'utm_campaign',
  'utm_term', 'utm_content', 'fbclid', 'gclid', 'ref',
  'source', 'mc_cid', 'mc_eid',
])

function cleanUrlClient(raw: string): string {
  try {
    const parsed = new URL(raw.trim())
    const cleaned = new URLSearchParams()
    parsed.searchParams.forEach((value, key) => {
      if (!TRACKING_PARAMS.has(key.toLowerCase())) {
        cleaned.append(key, value)
      }
    })
    parsed.search = cleaned.toString()
    parsed.hash = ''  // strip fragment
    return parsed.toString()
  } catch {
    return raw.trim()
  }
}

export const URLInputForm: React.FC = () => {
  const navigate = useNavigate()
  const startPolling = useAppStore((state) => state.startPolling)

  const [urlInput, setUrlInput] = useState('')
  const [cleanedUrl, setCleanedUrl] = useState('')  // cleaned version shown to user
  const [productInput, setProductInput] = useState('SolidWorks')
  const [locationInput, setLocationInput] = useState('Coimbatore')
  const [error, setError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [detection, setDetection] = useState<PlatformDetectResult | null>(null)
  const [isDetecting, setIsDetecting] = useState(false)
  const debounceTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Debounced platform detection — fires 600ms after user stops typing
  const handleUrlChange = useCallback((value: string) => {
    setUrlInput(value)
    setDetection(null)

    // Clean URL client-side immediately so we can show the diff note
    const cleaned = value.startsWith('http') ? cleanUrlClient(value) : value
    setCleanedUrl(cleaned)

    if (debounceTimer.current) clearTimeout(debounceTimer.current)

    if (!cleaned.startsWith('http')) return

    debounceTimer.current = setTimeout(async () => {
      try {
        setIsDetecting(true)
        const result = await detectPlatform(cleaned)  // detect on cleaned URL
        setDetection(result)
      } catch {
        setDetection(null)
      } finally {
        setIsDetecting(false)
      }
    }, 600)
  }, [])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    const trimmedUrl = urlInput.trim()
    if (!trimmedUrl) {
      setError('Please provide a target URL.')
      return
    }
    if (!trimmedUrl.startsWith('http://') && !trimmedUrl.startsWith('https://')) {
      setError('Target URL must start with http:// or https://')
      return
    }

    // Use the already-cleaned URL for submission
    const urlToSubmit = cleanedUrl && cleanedUrl.startsWith('http') ? cleanedUrl : trimmedUrl

    try {
      setIsLoading(true)
      const res = await submitJob(urlToSubmit, productInput.trim(), locationInput.trim())

      // Save to localStorage for recent list
      const recentJobs = JSON.parse(localStorage.getItem('recent_jobs') || '[]')
      const newJobItem = {
        id: res.job_id,
        url: urlToSubmit,  // store the cleaned URL in history
        product: productInput,
        input_mode: res.input_mode,
        platform: res.platform_detected,
        date: new Date().toISOString(),
        status: 'pending',
      }
      const updatedJobs = [newJobItem, ...recentJobs.filter((j: any) => j.url !== trimmedUrl)].slice(0, 5)
      localStorage.setItem('recent_jobs', JSON.stringify(updatedJobs))

      startPolling(res.job_id)
      navigate(`/results/${res.job_id}`)
    } catch (err: any) {
      console.error(err)
      const apiErr = err.response?.data?.detail || 'Failed to submit URL. Please check your connection and try again.'
      setError(apiErr)
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="w-full max-w-2xl mx-auto p-8 rounded-2xl bg-slate-900/60 border border-slate-800 backdrop-blur-xl shadow-2xl transition-all duration-300">
      <form onSubmit={handleSubmit} className="space-y-5">

        {/* URL Input */}
        <div className="space-y-2">
          <label className="block text-sm font-semibold text-slate-300 flex items-center gap-2">
            <Link2 className="h-4 w-4 text-cyan-400" />
            Enter a URL to analyse
          </label>
          <div className="relative">
            <input
              type="text"
              value={urlInput}
              onChange={(e) => handleUrlChange(e.target.value)}
              disabled={isLoading}
              placeholder="https://www.indiamart.com  or  https://www.example-mfg.com"
              className="w-full px-4 py-3.5 pl-11 rounded-lg bg-slate-950 border border-slate-800 text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:border-transparent transition-all disabled:opacity-50"
            />
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 h-5 w-5 text-slate-500" />
          </div>

          {/* Tracking-parameter strip note */}
          {urlInput.startsWith('http') && cleanedUrl && cleanedUrl !== urlInput.trim() && (
            <div className="flex items-center gap-2 text-xs text-slate-400 pl-1">
              <Scissors className="h-3 w-3 text-slate-500 shrink-0" />
              <span>
                Tracking parameters removed.{' '}
                <span className="text-slate-500 font-mono break-all">{cleanedUrl}</span>
              </span>
            </div>
          )}

          {/* Platform detection badge */}
          {isDetecting && (
            <div className="flex items-center gap-2 text-xs text-slate-500 pl-1">
              <div className="h-3 w-3 border border-slate-500 border-t-transparent rounded-full animate-spin" />
              Detecting URL type...
            </div>
          )}
          {detection && !isDetecting && detection.platform_type === 'disabled' && (
            // Special warning: recognised platform but API key not configured
            <div className="flex items-start gap-2.5 px-3.5 py-2.5 rounded-lg text-xs border bg-amber-950/40 border-amber-700/60 text-amber-200 transition-all duration-300">
              <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
              <span>
                <strong className="font-semibold text-amber-300">Google Maps search is not available</strong>
                {' '}— Maps API key not configured.{' '}
                Try submitting a direct company URL,{' '}
                <strong>IndiaMART</strong>, or <strong>Tradeindia</strong> instead.
              </span>
            </div>
          )}
          {detection && !isDetecting && detection.platform_type !== 'disabled' && (
            <div
              className={`flex items-start gap-2.5 px-3.5 py-2.5 rounded-lg text-xs border transition-all duration-300 ${
                detection.is_platform
                  ? 'bg-amber-950/30 border-amber-800/50 text-amber-300'
                  : 'bg-emerald-950/30 border-emerald-800/50 text-emerald-300'
              }`}
            >
              {detection.is_platform ? (
                <Building2 className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
              ) : (
                <Globe className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
              )}
              <span>{detection.message}</span>
            </div>
          )}
          {!detection && !isDetecting && (
            <p className="text-xs text-slate-500">
              Accepts company URLs or platforms: IndiaMART, Tradeindia, Tracxn, and more.
            </p>
          )}
        </div>

        {/* Product Input */}
        <div className="space-y-2">
          <label className="block text-sm font-semibold text-slate-300 flex items-center gap-2">
            <Cpu className="h-4 w-4 text-purple-400" />
            Evaluate purchase likelihood for:
          </label>
          <input
            type="text"
            value={productInput}
            onChange={(e) => setProductInput(e.target.value)}
            disabled={isLoading}
            className="w-full px-4 py-3 rounded-lg bg-slate-950 border border-slate-800 text-white focus:outline-none focus:ring-2 focus:ring-cyan-500 transition-all disabled:opacity-50"
          />
        </div>

        {/* Location Input — only shown in platform mode or always visible */}
        <div className="space-y-2">
          <label className="block text-sm font-semibold text-slate-300 flex items-center gap-2">
            <MapPin className="h-4 w-4 text-sky-400" />
            Target geography (for platform search):
          </label>
          <input
            type="text"
            value={locationInput}
            onChange={(e) => setLocationInput(e.target.value)}
            disabled={isLoading}
            placeholder="Coimbatore"
            className="w-full px-4 py-3 rounded-lg bg-slate-950 border border-slate-800 text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-cyan-500 transition-all disabled:opacity-50"
          />
        </div>

        {/* Error */}
        {error && (
          <div className="flex items-start gap-3 p-3.5 bg-red-950/40 border border-red-900/50 rounded-lg text-red-300 text-sm animate-pulse">
            <AlertCircle className="h-5 w-5 shrink-0 text-red-400" />
            <span>{error}</span>
          </div>
        )}

        {/* Submit button */}
        <button
          type="submit"
          disabled={isLoading}
          className="w-full flex items-center justify-center gap-2 py-4 rounded-xl bg-gradient-to-r from-cyan-600 via-sky-600 to-purple-600 hover:from-cyan-500 hover:via-sky-500 hover:to-purple-500 text-white font-bold text-base shadow-lg hover:shadow-xl transition-all duration-300 cursor-pointer disabled:opacity-50"
        >
          {isLoading ? (
            <div className="h-5 w-5 border-2 border-white/20 border-t-white rounded-full animate-spin" />
          ) : (
            <>
              {detection?.is_platform ? 'Search & Discover Leads' : 'Discover Leads'}
              <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-1" />
            </>
          )}
        </button>
      </form>
    </div>
  )
}
