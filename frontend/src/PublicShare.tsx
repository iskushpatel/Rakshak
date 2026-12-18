import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, ShieldCheck, TrainFront } from 'lucide-react'
import { apiFetch } from './api'

type PublicData = {
  journey: { train1_number: string; train1_from: string; train1_to: string; train1_scheduled_arrival: string; train2_number: string; train2_to: string; train2_scheduled_departure: string; junction_station: string; preferred_buffer_minutes: number; status: string }
  risk: { risk_level: string; risk_score: number | null; recommended_action: string; confidence: string; source?: string; evaluated_at?: string | null; live_state?: { source: string; updated_at: string; current_delay_minutes: number } | null }
}

const format = (value: string) => new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })
const statusLabels: Record<string, string> = { watching: 'Monitoring', tight: 'Tight connection', high_risk: 'High connection risk', missed: 'Connection at risk', safe: 'Buffer looks good', completed: 'Completed', cancelled: 'Monitoring cancelled' }
const statusLabel = (value: string) => statusLabels[value] ?? 'Status unavailable'

export default function PublicShare({ token }: { token: string }) {
  const [data, setData] = useState<PublicData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const response = await apiFetch(`/api/journeys/live/${token}/`)
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? 'This share link is no longer available.')
      setData(body)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load this shared journey.')
    } finally {
      setLoading(false)
    }
  }, [token])

  useEffect(() => { void load() }, [load])

  return <main className="share-shell">
    <header className="share-brand"><span className="brand-mark"><ShieldCheck size={19}/></span>rakshak<span className="brand-period">.</span></header>
    {loading ? <section className="share-card share-state" role="status"><span className="loading-dot"/>Loading shared journey…</section> : error ? <section className="share-card share-state"><span className="help-icon"><AlertCircle size={18}/></span><h1>We couldn’t open this link</h1><p>{error}</p><button className="primary-button" onClick={() => void load()}>Try again</button></section> : data && <article className="share-card">
      <div className="eyebrow">READ-ONLY JOURNEY SNAPSHOT</div>
      <h1>{data.journey.train1_from} to {data.journey.train2_to}</h1>
      <p className="share-transfer">Change trains at {data.journey.junction_station}</p>
      <div className="share-route">
        <div><strong>{format(data.journey.train1_scheduled_arrival)}</strong><small>Train {data.journey.train1_number} · reaches transfer</small></div>
        <TrainFront size={18}/>
        <div><strong>{format(data.journey.train2_scheduled_departure)}</strong><small>Train {data.journey.train2_number} · leaves transfer</small></div>
      </div>
      <div className="share-risk">
        <div className="risk-heading"><div><span className={`risk-badge ${data.risk.risk_level}`}>{statusLabel(data.risk.risk_level)}</span><small className="risk-caption">Connection risk estimate</small></div><strong>{data.risk.risk_score ?? '—'}<small>/100</small></strong></div>
        <p className="risk-action">{data.risk.recommended_action}</p>
        <div className={`data-status data-${data.risk.source ?? 'pending'}`}><span className="status-dot"/><span>{data.risk.source === 'railcore' ? 'RailCore status received' : data.risk.source === 'stale' ? 'Last train status is stale' : 'Live train status unavailable'}</span><span className="data-detail">Confidence {data.risk.confidence}</span></div>
        {data.risk.live_state?.updated_at && <small className="share-updated">Last train status: {format(data.risk.live_state.updated_at)}</small>}
      </div>
      <div className="share-privacy"><ShieldCheck size={16}/><p>This is a read-only snapshot. Anyone with this link can view these journey details. Open the link again to load the latest available status.</p></div>
      <footer>{data.journey.preferred_buffer_minutes} minute transfer buffer · Times shown in India time (IST)</footer>
    </article>}
  </main>
}
