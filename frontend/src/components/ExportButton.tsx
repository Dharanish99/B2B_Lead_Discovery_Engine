import React, { useState, useRef, useEffect } from 'react'
import { Download, ChevronDown, FileSpreadsheet, FileJson, Loader2 } from 'lucide-react'
import { exportLeads } from '../api/client'

interface ExportButtonProps {
  jobId: string
}

export const ExportButton: React.FC<ExportButtonProps> = ({ jobId }) => {
  const [isOpen, setIsOpen] = useState(false)
  const [loadingFormat, setLoadingFormat] = useState<'csv' | 'json' | null>(null)
  const dropdownRef = useRef<HTMLDivElement>(null)

  // Auto-close dropdown when clicking outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const handleExport = async (format: 'csv' | 'json') => {
    try {
      setLoadingFormat(format)
      setIsOpen(false)
      await exportLeads(jobId, format)
    } catch (err) {
      console.error('Export failed:', err)
      alert(`Export failed for format ${format.toUpperCase()}. Please try again.`)
    } finally {
      setLoadingFormat(null)
    }
  }

  return (
    <div className="relative inline-block text-left" ref={dropdownRef}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        disabled={loadingFormat !== null}
        className="inline-flex items-center justify-center gap-2 px-4 py-2 text-sm font-semibold rounded-lg bg-gradient-to-r from-cyan-600 to-sky-600 hover:from-cyan-500 hover:to-sky-500 text-white shadow-md hover:shadow-lg transition-all duration-200 cursor-pointer disabled:opacity-50"
      >
        {loadingFormat ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <Download className="h-4 w-4" />
        )}
        Export Leads
        <ChevronDown className="h-3.5 w-3.5 transition-transform duration-200" />
      </button>

      {isOpen && (
        <div className="absolute right-0 mt-2 w-44 rounded-lg bg-slate-900 border border-slate-800 shadow-xl z-50 overflow-hidden transform transition-all duration-200">
          <div className="py-1">
            <button
              onClick={() => handleExport('csv')}
              className="flex items-center gap-2.5 w-full px-4 py-2.5 text-sm text-slate-300 hover:bg-slate-800 hover:text-white transition-colors text-left cursor-pointer"
            >
              <FileSpreadsheet className="h-4 w-4 text-emerald-400" />
              Export CSV
            </button>
            <button
              onClick={() => handleExport('json')}
              className="flex items-center gap-2.5 w-full px-4 py-2.5 text-sm text-slate-300 hover:bg-slate-800 hover:text-white transition-colors text-left cursor-pointer"
            >
              <FileJson className="h-4 w-4 text-orange-400" />
              Export JSON
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
