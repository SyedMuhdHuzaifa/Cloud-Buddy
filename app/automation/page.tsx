'use client'

import { useEffect, useState } from 'react'
import { useRouter } from 'next/navigation'
import {
  Zap,
  Play,
  Square,
  ArrowLeftRight,
  RotateCcw,
  CheckCircle2,
  XCircle,
  Clock,
  AlertTriangle,
  ChevronDown,
  Shield,
  Server,
  Database,
  HardDrive,
} from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { isLoggedIn } from '@/lib/auth'
import {
  apiClient,
  type AutomationPayload,
  type AutomationPreview,
  type AutomationLogEntry,
} from '@/lib/api'

/* ─── action config ──────────────────────────────────────────── */

const ACTION_OPTIONS = [
  { value: 'stop_ec2',      label: 'Stop EC2 Instance',         group: 'EC2' },
  { value: 'start_ec2',     label: 'Start EC2 Instance',        group: 'EC2' },
  { value: 'resize_ec2',    label: 'Resize EC2 Instance',       group: 'EC2' },
  { value: 'migrate_ec2',   label: 'Migrate EC2 (cross-region)',group: 'EC2' },
  { value: 'stop_rds',      label: 'Stop RDS Instance',         group: 'RDS' },
  { value: 'start_rds',     label: 'Start RDS Instance',        group: 'RDS' },
  { value: 'migrate_rds',   label: 'Migrate RDS (cross-region)',group: 'RDS' },
  { value: 's3_lifecycle',  label: 'S3 Lifecycle Rule',         group: 'S3'  },
] as const

const STATUS_COLORS: Record<string, string> = {
  pending:     'text-amber-400',
  success:     'text-emerald-400',
  failed:      'text-red-400',
  rolled_back: 'text-indigo-400',
}

const STATUS_ICONS: Record<string, React.ReactNode> = {
  pending:     <Clock className="size-4" />,
  success:     <CheckCircle2 className="size-4" />,
  failed:      <XCircle className="size-4" />,
  rolled_back: <RotateCcw className="size-4" />,
}

const GROUP_ICONS: Record<string, React.ReactNode> = {
  EC2: <Server className="size-4 text-indigo-400" />,
  RDS: <Database className="size-4 text-amber-400" />,
  S3:  <HardDrive className="size-4 text-emerald-400" />,
}

/* ─── page component ─────────────────────────────────────────── */

export default function AutomationPage() {
  const router = useRouter()

  // auth check
  const [isChecking, setIsChecking] = useState(true)
  useEffect(() => {
    if (!isLoggedIn()) { router.replace('/login'); return }
    setIsChecking(false)
  }, [router])

  // form state
  const [action, setAction] = useState('')
  const [resourceId, setResourceId] = useState('')
  const [region, setRegion] = useState('us-east-1')
  const [reason, setReason] = useState('')
  const [estimatedSaving, setEstimatedSaving] = useState('')
  const [paramsJson, setParamsJson] = useState('{}')

  // workflow state
  const [preview, setPreview] = useState<AutomationPreview | null>(null)
  const [result, setResult] = useState<{ status: string; message: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [step, setStep] = useState<'form' | 'preview' | 'done'>('form')

  // audit log
  const [logs, setLogs] = useState<AutomationLogEntry[]>([])
  const [logsLoading, setLogsLoading] = useState(false)

  // credential check
  const [credStatus, setCredStatus] = useState<string | null>(null)

  const fetchLogs = async () => {
    setLogsLoading(true)
    try { setLogs(await apiClient.automationLog(20)) }
    catch { /* silent */ }
    finally { setLogsLoading(false) }
  }

  useEffect(() => { if (!isChecking) fetchLogs() }, [isChecking])

  /* ─── handlers ─────────────────────────────────────────────── */

  const handleTrigger = async () => {
    setError(null)
    setResult(null)
    setLoading(true)
    try {
      let parsedParams: Record<string, any> = {}
      try { parsedParams = JSON.parse(paramsJson) } catch { throw new Error('Invalid JSON in params') }

      const payload: AutomationPayload = {
        action,
        resource_id: resourceId,
        region,
        reason,
        estimated_saving_usd: estimatedSaving ? parseFloat(estimatedSaving) : null,
        params: parsedParams,
      }
      const prev = await apiClient.automationTrigger(payload)
      setPreview(prev)
      setStep('preview')
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleConfirm = async () => {
    if (!preview) return
    setLoading(true)
    setError(null)
    try {
      const res = await apiClient.automationConfirm(preview.log_id)
      setResult({ status: res.status, message: res.message })
      setStep('done')
      fetchLogs()
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleRollback = async (logId: string) => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiClient.automationRollback(logId)
      setResult({ status: 'rolled_back', message: res.message })
      fetchLogs()
    } catch (e: any) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }

  const handleCredCheck = async () => {
    setCredStatus(null)
    try {
      const res = await apiClient.automationHealthCredentials()
      setCredStatus(`✅ Valid — Account: ${res.account}`)
    } catch (e: any) {
      setCredStatus(`❌ ${e.message}`)
    }
  }

  const resetForm = () => {
    setStep('form')
    setPreview(null)
    setResult(null)
    setError(null)
  }

  /* ─── render ───────────────────────────────────────────────── */

  if (isChecking) {
    return (
      <main className="flex min-h-[calc(100vh-4rem)] items-center justify-center bg-background">
        <div className="text-center space-y-4">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary mx-auto" />
          <p className="text-secondary">Loading...</p>
        </div>
      </main>
    )
  }

  return (
    <main className="bg-background px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
      <div className="mx-auto max-w-[1280px] space-y-8">

        {/* Header */}
        <section className="space-y-4">
          <div className="flex items-center gap-3">
            <div className="flex size-10 items-center justify-center rounded-lg bg-gradient-to-br from-amber-500 to-orange-600 shadow-lg shadow-amber-500/25">
              <Zap className="size-5 text-white" />
            </div>
            <div>
              <p className="text-sm font-medium tracking-[0.28em] text-secondary uppercase">Infrastructure</p>
              <h1 className="text-4xl text-white">Automation Center</h1>
            </div>
          </div>
          <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
            Preview, execute, and rollback AWS infrastructure changes with full audit trail.
            Actions follow a safe preview → confirm → rollback workflow.
          </p>

          {/* Credential check */}
          <div className="flex items-center gap-3">
            <Button onClick={handleCredCheck} variant="outline" className="border-border text-secondary hover:text-white h-9 text-xs">
              <Shield className="size-3.5 mr-1.5" /> Check AWS Credentials
            </Button>
            {credStatus && <span className="text-xs text-muted-foreground">{credStatus}</span>}
          </div>
        </section>

        {/* Error */}
        {error && (
          <div className="flex gap-3 rounded-lg border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-200">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-red-400" />
            <p>{error}</p>
          </div>
        )}

        {/* Result banner */}
        {result && (
          <div className={`flex gap-3 rounded-lg border p-4 text-sm ${
            result.status === 'success' ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
              : result.status === 'rolled_back' ? 'border-indigo-500/30 bg-indigo-500/10 text-indigo-200'
              : 'border-red-500/30 bg-red-500/10 text-red-200'
          }`}>
            {result.status === 'success' ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" /> : <XCircle className="mt-0.5 size-4 shrink-0" />}
            <p><strong className="capitalize">{result.status}</strong> — {result.message}</p>
          </div>
        )}

        <div className="grid gap-8 xl:grid-cols-[1fr_1fr]">

          {/* ─── Left Column: Action Form / Preview ─── */}
          <div className="space-y-6">

            {step === 'form' && (
              <Card className="p-6 space-y-5">
                <div>
                  <p className="text-sm tracking-[0.24em] text-white uppercase mb-1">New Action</p>
                  <p className="text-xs text-muted-foreground">Configure an AWS automation action</p>
                </div>

                {/* Action select */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="action-select">Action Type</label>
                  <div className="relative">
                    <select
                      id="action-select"
                      value={action}
                      onChange={(e) => setAction(e.target.value)}
                      className="w-full appearance-none rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 pr-10 text-sm text-white focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                    >
                      <option value="" disabled>Select an action…</option>
                      {(['EC2', 'RDS', 'S3'] as const).map((group) => (
                        <optgroup key={group} label={group}>
                          {ACTION_OPTIONS.filter((o) => o.group === group).map((o) => (
                            <option key={o.value} value={o.value}>{o.label}</option>
                          ))}
                        </optgroup>
                      ))}
                    </select>
                    <ChevronDown className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                  </div>
                </div>

                {/* Resource ID */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="resource-id">Resource ID</label>
                  <input
                    id="resource-id"
                    type="text"
                    value={resourceId}
                    onChange={(e) => setResourceId(e.target.value)}
                    placeholder="e.g. i-0123456789abcdef0"
                    className="w-full rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 text-sm text-white placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>

                {/* Region */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="region">AWS Region</label>
                  <input
                    id="region"
                    type="text"
                    value={region}
                    onChange={(e) => setRegion(e.target.value)}
                    placeholder="us-east-1"
                    className="w-full rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 text-sm text-white placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>

                {/* Reason */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="reason">Reason</label>
                  <input
                    id="reason"
                    type="text"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="e.g. Reduce idle compute cost"
                    className="w-full rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 text-sm text-white placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>

                {/* Estimated saving */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="est-saving">Estimated Saving (USD/month, optional)</label>
                  <input
                    id="est-saving"
                    type="number"
                    step="0.01"
                    value={estimatedSaving}
                    onChange={(e) => setEstimatedSaving(e.target.value)}
                    placeholder="0.00"
                    className="w-full rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 text-sm text-white placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>

                {/* Params JSON */}
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-secondary" htmlFor="params-json">Params (JSON)</label>
                  <textarea
                    id="params-json"
                    value={paramsJson}
                    onChange={(e) => setParamsJson(e.target.value)}
                    rows={3}
                    className="w-full rounded-lg border border-border bg-[#0d0d14] px-3 py-2.5 text-sm text-white font-mono placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                  <p className="text-[11px] text-muted-foreground">
                    Action-specific parameters. E.g. {`{"instance_type": "t3.small"}`} for resize_ec2
                  </p>
                </div>

                <Button
                  onClick={handleTrigger}
                  disabled={loading || !action || !resourceId || !reason}
                  className="w-full h-11 bg-gradient-to-b from-amber-500 to-orange-600 text-white hover:from-amber-400 hover:to-orange-500 disabled:opacity-40"
                >
                  {loading ? (
                    <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white mr-2" />
                  ) : (
                    <Play className="size-4 mr-2" />
                  )}
                  Run Preflight Check
                </Button>
              </Card>
            )}

            {step === 'preview' && preview && (
              <Card className="p-6 space-y-5">
                <div>
                  <p className="text-sm tracking-[0.24em] text-emerald-400 uppercase mb-1">Preflight Passed</p>
                  <p className="text-xs text-muted-foreground">Review the preview and confirm to execute</p>
                </div>

                <div className="rounded-lg border border-border bg-[#0d0d14] p-4 space-y-3">
                  <div className="grid grid-cols-2 gap-3 text-sm">
                    <div>
                      <p className="text-xs text-muted-foreground">Action</p>
                      <p className="text-white font-medium">{preview.action}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Resource</p>
                      <p className="text-white font-medium break-all">{preview.resource_id}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Region</p>
                      <p className="text-white">{preview.region}</p>
                    </div>
                    {preview.estimated_saving_usd && (
                      <div>
                        <p className="text-xs text-muted-foreground">Est. Saving</p>
                        <p className="text-emerald-400 font-medium">${preview.estimated_saving_usd.toFixed(2)}/mo</p>
                      </div>
                    )}
                  </div>
                </div>

                {/* Before state */}
                <div className="space-y-1.5">
                  <p className="text-xs font-medium text-secondary">Current State Snapshot</p>
                  <pre className="rounded-lg border border-border bg-[#0d0d14] p-3 text-xs text-muted-foreground overflow-auto max-h-40 font-mono">
                    {JSON.stringify(preview.before_state, null, 2)}
                  </pre>
                </div>

                {/* Warnings */}
                {preview.preflight_warnings.length > 0 && (
                  <div className="space-y-2">
                    {preview.preflight_warnings.map((w, i) => (
                      <div key={i} className="flex gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                        <AlertTriangle className="size-3.5 shrink-0 mt-0.5 text-amber-400" />
                        <p>{w}</p>
                      </div>
                    ))}
                  </div>
                )}

                <div className="flex gap-3">
                  <Button
                    onClick={handleConfirm}
                    disabled={loading}
                    className="flex-1 h-11 bg-gradient-to-b from-emerald-500 to-emerald-700 text-white hover:from-emerald-400 hover:to-emerald-600"
                  >
                    {loading ? (
                      <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white mr-2" />
                    ) : (
                      <CheckCircle2 className="size-4 mr-2" />
                    )}
                    Confirm &amp; Execute
                  </Button>
                  <Button onClick={resetForm} variant="outline" className="border-border text-secondary hover:text-white h-11">
                    Cancel
                  </Button>
                </div>
              </Card>
            )}

            {step === 'done' && (
              <Card className="p-6 space-y-5 text-center">
                <div className="flex flex-col items-center gap-3">
                  <div className="flex size-14 items-center justify-center rounded-full bg-emerald-500/20">
                    <CheckCircle2 className="size-7 text-emerald-400" />
                  </div>
                  <p className="text-lg text-white">Action Complete</p>
                  <p className="text-sm text-muted-foreground">
                    Check the audit log for details. You can rollback successful actions.
                  </p>
                </div>
                <Button onClick={resetForm} className="w-full h-11 bg-gradient-to-b from-indigo-500 to-indigo-700 text-white hover:from-indigo-400 hover:to-indigo-600">
                  <ArrowLeftRight className="size-4 mr-2" /> New Action
                </Button>
              </Card>
            )}
          </div>

          {/* ─── Right Column: Audit Log ─── */}
          <div className="space-y-4">
            <Card className="p-6 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-sm tracking-[0.24em] text-white uppercase">Audit Log</p>
                  <p className="text-xs text-muted-foreground mt-0.5">Recent automation actions</p>
                </div>
                <Button onClick={fetchLogs} variant="outline" className="border-border text-secondary hover:text-white h-8 text-xs px-3">
                  Refresh
                </Button>
              </div>

              {logsLoading && (
                <div className="flex justify-center py-8">
                  <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-primary" />
                </div>
              )}

              {!logsLoading && logs.length === 0 && (
                <div className="rounded-lg border border-border bg-[#0d0d14] p-6 text-center">
                  <p className="text-sm text-muted-foreground">No automation actions recorded yet.</p>
                </div>
              )}

              {!logsLoading && logs.length > 0 && (
                <div className="space-y-3 max-h-[600px] overflow-y-auto pr-1">
                  {logs.map((log) => {
                    const actionMeta = ACTION_OPTIONS.find((o) => o.value === log.action)
                    const group = actionMeta?.group || 'EC2'
                    return (
                      <div key={log.id} className="rounded-lg border border-border bg-[#0d0d14] p-4 space-y-3">
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-2">
                            {GROUP_ICONS[group]}
                            <div>
                              <p className="text-sm font-medium text-white">{actionMeta?.label || log.action}</p>
                              <p className="text-xs text-muted-foreground break-all">{log.resource_id}</p>
                            </div>
                          </div>
                          <div className={`flex items-center gap-1.5 text-xs font-medium ${STATUS_COLORS[log.status] || 'text-muted-foreground'}`}>
                            {STATUS_ICONS[log.status]}
                            <span className="capitalize">{log.status}</span>
                          </div>
                        </div>

                        <div className="grid grid-cols-2 gap-2 text-xs">
                          <div>
                            <span className="text-muted-foreground">Region:</span>{' '}
                            <span className="text-secondary">{log.region}</span>
                          </div>
                          <div>
                            <span className="text-muted-foreground">Time:</span>{' '}
                            <span className="text-secondary">{new Date(log.created_at).toLocaleString()}</span>
                          </div>
                        </div>

                        <p className="text-xs text-muted-foreground italic">{log.reason}</p>

                        {log.error_message && (
                          <div className="rounded border border-red-500/30 bg-red-500/10 p-2 text-xs text-red-300">
                            {log.error_message}
                          </div>
                        )}

                        {log.status === 'success' && (
                          <Button
                            onClick={() => handleRollback(log.id)}
                            disabled={loading}
                            variant="outline"
                            className="h-7 text-xs border-indigo-500/40 text-indigo-400 hover:bg-indigo-500/10 hover:text-indigo-300"
                          >
                            <RotateCcw className="size-3 mr-1.5" /> Rollback
                          </Button>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </Card>
          </div>
        </div>

      </div>
    </main>
  )
}
