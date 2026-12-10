"use client"

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import { API_ORIGIN } from '@/lib/api-origin'
import { authHeaders, isLoggedIn } from '@/lib/auth'

type Report = { id: string; name: string; created_at: string }

export default function ReportsPage() {
  const router = useRouter()
  const [reports, setReports] = useState<Report[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!isLoggedIn()) { router.replace('/login'); return }
    const request = new AbortController()
    fetch(API_ORIGIN + '/api/reports', { headers: authHeaders(), signal: request.signal })
      .then(response => {
        if (!response.ok) throw new Error('Your report history could not be loaded.')
        return response.json()
      })
      .then(setReports)
      .catch(failure => { if (failure.name !== 'AbortError') setError(failure.message) })
    return () => request.abort()
  }, [router])

  return (
    <main className="mx-auto max-w-4xl px-5 py-12">
      <h1 className="text-3xl font-semibold">Cost reports</h1>
      <p className="mt-3 text-muted-foreground">Reopen a previous analysis or upload another cost report.</p>
      <Link href="/upload" className="mt-5 inline-block rounded-lg bg-primary px-4 py-2 text-primary-foreground">New analysis</Link>
      {error && <p className="mt-5" role="alert">{error}</p>}
      {!error && reports === null && <p className="mt-5" role="status">Loading reports…</p>}
      {reports?.length === 0 && <p className="mt-5">There are no saved reports for this account yet.</p>}
      <ul className="mt-6 divide-y rounded-xl border">
        {reports?.map(report => (
          <li key={report.id} className="flex flex-wrap items-center justify-between gap-3 p-4">
            <div><p className="font-medium">{report.name}</p><time className="text-sm text-muted-foreground" dateTime={report.created_at}>{new Date(report.created_at).toLocaleString()}</time></div>
            <button className="rounded-md border px-3 py-2" onClick={() => {
              localStorage.setItem('reportId', report.id)
              router.push('/dashboard')
            }}>Open report</button>
          </li>
        ))}
      </ul>
    </main>
  )
}
