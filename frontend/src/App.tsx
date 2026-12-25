import { FormEvent, useEffect, useState } from 'react'
import { AuthGate } from './AuthGate'
import { apiFetch } from './api'
import PublicShare from './PublicShare'
import { ArrowUpRight, Bell, Clock3, Plus, ShieldCheck, TrainFront, UsersRound, X } from 'lucide-react'

type Risk = { risk_score: number | null; risk_level: string; journey_status?: string; recommended_action: string; confidence: string; source?: string; live_state?: { current_delay_minutes: number; updated_at: string; source: string } | null }
type Journey = { id: string; train1_number: string; train1_from: string; train1_to: string; train1_scheduled_departure: string; train1_scheduled_arrival: string; train2_number: string; train2_from: string; train2_to: string; train2_scheduled_departure: string; junction_station: string; preferred_buffer_minutes: number; status: string; share_token: string; created_at: string }
type WorkspaceTab = 'journeys' | 'past' | 'notifications'
type Preferences = { default_buffer_minutes: number; alert_aggressiveness: 'early' | 'balanced' | 'critical'; email_alerts_enabled: boolean; notification_email: string; email_status: 'off' | 'pending_confirmation' | 'requested' | 'confirmed' }
type Alternative = { train_number: string; train_name: string; from_station_name: string | null; to_station_name: string | null; departure_at: string; arrival_time: string | null; duration_minutes: number | null; classes: string[] }

const API = import.meta.env.VITE_API_URL ?? ''
const blank = { train1_number: '', train1_from: '', train1_to: '', train1_scheduled_departure: '', train1_scheduled_arrival: '', train2_number: '', train2_from: '', train2_to: '', train2_scheduled_departure: '', junction_station: '', preferred_buffer_minutes: 30 }
const formatDate = (value: string) => new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })
const formatTime = (value: string) => new Date(value).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' })
const parseIstLocal = (value: string) => new Date(`${value}:00+05:30`)
const statusLabels: Record<string, string> = { draft: 'Not monitoring', watching: 'Monitoring', tight: 'Tight connection', high_risk: 'High connection risk', missed: 'Connection at risk', safe: 'Buffer looks good', completed: 'Completed', cancelled: 'Monitoring cancelled' }
const statusLabel = (status: string) => statusLabels[status] ?? 'Status unavailable'
const sourceLabel = (source?: string) => source === 'railcore' ? 'RailCore status received' : source === 'stale' ? 'Last train status is stale' : source === 'unavailable' ? 'Live train status unavailable' : 'Waiting for first status check'

function Workspace() {
  const [journeys, setJourneys] = useState<Journey[]>([])
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('journeys')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [finishing, setFinishing] = useState<string | null>(null)
  const [finishError, setFinishError] = useState('')
  const [finishingSave, setFinishingSave] = useState(false)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState(blank)
  const [risks, setRisks] = useState<Record<string, Risk>>({})
  const [riskErrors, setRiskErrors] = useState<Record<string, string>>({})
  const [riskLoading, setRiskLoading] = useState<Record<string, boolean>>({})
  const [accuracy, setAccuracy] = useState<{ completed_journeys: number; total_journeys: number; correct_predictions: number; accuracy_percent: number | null; reports?: { journey_id: string; actual_outcome: string; predicted_outcome: string; was_correct: boolean; created_at: string }[] } | null>(null)
  const [preferences, setPreferences] = useState<Preferences>({ default_buffer_minutes: 30, alert_aggressiveness: 'balanced', email_alerts_enabled: false, notification_email: '', email_status: 'off' })
  const [preferencesLoading, setPreferencesLoading] = useState(false)
  const [preferencesSaving, setPreferencesSaving] = useState(false)
  const [preferencesMessage, setPreferencesMessage] = useState('')
  const [alternatives, setAlternatives] = useState<Record<string, Alternative[]>>({})
  const [alternativeErrors, setAlternativeErrors] = useState<Record<string, string>>({})
  const [alternativeLoading, setAlternativeLoading] = useState<Record<string, boolean>>({})
  const [delays, setDelays] = useState<Record<string, string>>({})
  const visibleJourneys = journeys
    .filter(j => activeTab === 'past' ? ['completed', 'cancelled'].includes(j.status) : !['completed', 'cancelled'].includes(j.status))
    .sort((a, b) => {
      if (activeTab !== 'journeys') return 0
      const aActive = ['watching', 'tight', 'high_risk', 'missed', 'safe'].includes(a.status)
      const bActive = ['watching', 'tight', 'high_risk', 'missed', 'safe'].includes(b.status)
      if (aActive !== bActive) return aActive ? -1 : 1
      const aUrgent = ['high_risk', 'missed'].includes(a.status)
      const bUrgent = ['high_risk', 'missed'].includes(b.status)
      if (aUrgent !== bUrgent) return aUrgent ? -1 : 1
      return new Date(a.train2_scheduled_departure).getTime() - new Date(b.train2_scheduled_departure).getTime()
    })

  const refresh = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await apiFetch(`${API}/api/journeys/`)
      const body = await response.json().catch(() => ({}))
      if (!response.ok) {
        if (response.status === 401 || response.status === 403) throw new Error('Your sign-in is no longer valid. Sign out, then sign in again.')
        throw new Error(body.detail ?? `Could not load journeys (HTTP ${response.status}).`)
      }
      setJourneys(Array.isArray(body) ? body : [])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not reach the Rakshak service.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void refresh() }, [])

  useEffect(() => {
    if (activeTab !== 'notifications') return
    let cancelled = false
    setPreferencesLoading(true)
    setPreferencesMessage('')
    void apiFetch(`${API}/api/journeys/settings/`).then(async response => {
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? 'Could not load account settings.')
      if (!cancelled) setPreferences(body)
    }).catch(e => {
      if (!cancelled) setPreferencesMessage(e instanceof Error ? e.message : 'Could not load account settings.')
    }).finally(() => {
      if (!cancelled) setPreferencesLoading(false)
    })
    return () => { cancelled = true }
  }, [activeTab])

  const savePreferences = async (event: FormEvent) => {
    event.preventDefault()
    setPreferencesSaving(true)
    setPreferencesMessage('')
    try {
      const response = await apiFetch(`${API}/api/journeys/settings/`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(preferences) })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? `Could not save settings (HTTP ${response.status}).`)
      setPreferences(body)
      setForm(old => ({ ...old, preferred_buffer_minutes: body.default_buffer_minutes }))
      setPreferencesMessage(body.email_status === 'pending_confirmation' ? 'Settings saved. Check your inbox and confirm the email subscription to receive alerts.' : 'Settings saved.')
    } catch (e) {
      setPreferencesMessage(e instanceof Error ? e.message : 'Could not save settings.')
    } finally {
      setPreferencesSaving(false)
    }
  }

  useEffect(() => {
    apiFetch(`${API}/api/journeys/accuracy/`).then(r => r.ok ? r.json() : null).then(setAccuracy).catch(() => setAccuracy(null))
  }, [journeys.length])

  const refreshRisk = async (id: string) => {
    setRiskLoading(old => ({ ...old, [id]: true }))
    setRiskErrors(old => ({ ...old, [id]: '' }))
    try {
      const response = await apiFetch(`${API}/api/journeys/${id}/risk/`)
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? `Risk check failed (HTTP ${response.status}).`)
      const risk: Risk = body
      setRisks(old => ({ ...old, [id]: risk }))
      if (risk.journey_status) setJourneys(old => {
        const current = old.find(j => j.id === id)
        if (!current || current.status === risk.journey_status) return old
        return old.map(j => j.id === id ? { ...j, status: risk.journey_status! } : j)
      })
    } catch (e) {
      setRiskErrors(old => ({ ...old, [id]: e instanceof Error ? e.message : 'Could not check connection risk.' }))
    } finally {
      setRiskLoading(old => ({ ...old, [id]: false }))
    }
  }

  useEffect(() => {
    const active = journeys.filter(j => !['draft', 'completed', 'cancelled'].includes(j.status)).map(j => j.id)
    active.forEach(id => void refreshRisk(id))
    const timer = window.setInterval(() => active.forEach(id => void refreshRisk(id)), 15 * 60 * 1000)
    return () => window.clearInterval(timer)
  }, [journeys])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const trainDeparture = parseIstLocal(form.train1_scheduled_departure)
      const arrival = parseIstLocal(form.train1_scheduled_arrival)
      const departure = parseIstLocal(form.train2_scheduled_departure)
      if ([trainDeparture, arrival, departure].some(value => Number.isNaN(value.getTime()))) throw new Error('Enter valid scheduled departure and arrival times.')
      if (trainDeparture >= arrival) throw new Error('Train 1 must leave its origin before it reaches your transfer station.')
      if (departure <= arrival) throw new Error('Train 2 must depart after train 1 reaches your transfer station.')
      if (departure <= new Date()) throw new Error('Choose a future connection so Rakshak can monitor it.')
      const response = await apiFetch(`${API}/api/journeys/`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...form, train1_scheduled_departure: trainDeparture.toISOString(), train1_scheduled_arrival: arrival.toISOString(), train2_scheduled_departure: departure.toISOString() }) })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(Object.entries(body).map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : value}`).join(' · ') || `Journey creation failed (HTTP ${response.status}).`)
      setCreating(false)
      setForm({ ...blank, preferred_buffer_minutes: preferences.default_buffer_minutes })
      setNotice('Journey saved. Start monitoring when you are ready.')
      await refresh()
    } catch (e) {
      setError(e instanceof TypeError ? 'Could not reach Rakshak. Check your connection and try again.' : e instanceof Error ? e.message : 'Could not save this journey.')
    } finally {
      setSaving(false)
    }
  }

  const start = async (id: string) => {
    try {
      const response = await apiFetch(`${API}/api/journeys/${id}/start/`, { method: 'POST' })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? `Could not start monitoring (HTTP ${response.status}).`)
      setActiveTab('journeys')
      setNotice('Monitoring started. The first live check runs when train 1 is due to leave.')
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start monitoring.')
    }
  }

  const simulate = async (id: string) => {
    try {
      const response = await apiFetch(`${API}/api/journeys/${id}/simulate_delay/`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ delay_minutes: Number(delays[id] ?? 0) }) })
      const result = await response.json()
      if (!response.ok) throw new Error(result.detail ?? 'Risk update failed.')
      setRisks(old => ({ ...old, [id]: result }))
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not update risk.')
    }
  }

  const share = async (token: string) => {
    try {
      await navigator.clipboard.writeText(`${location.origin}/live/${token}`)
      setNotice('Private share link copied. Anyone who has it can view this journey.')
      setError('')
    } catch {
      setError('Could not copy the share link. Check your browser clipboard permission.')
    }
  }

  const finish = (id: string) => { setFinishError(''); setFinishing(id) }
  const submitFinish = async (actual_outcome: 'connection_made' | 'connection_missed') => {
    if (!finishing) return
    setFinishingSave(true)
    setFinishError('')
    try {
      const response = await apiFetch(`${API}/api/journeys/${finishing}/finish/`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ actual_outcome }) })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? body.actual_outcome ?? `Could not finish journey (HTTP ${response.status}).`)
      setFinishing(null)
      setNotice('Journey completed and added to Past journeys.')
      await refresh()
      const accuracyResponse = await apiFetch(`${API}/api/journeys/accuracy/`)
      if (accuracyResponse.ok) setAccuracy(await accuracyResponse.json())
    } catch (e) {
      setFinishError(e instanceof Error ? e.message : 'Could not finish journey.')
    } finally {
      setFinishingSave(false)
    }
  }

  const cancel = async (id: string) => {
    if (!window.confirm('Cancel monitoring for this journey?')) return
    try {
      const response = await apiFetch(`${API}/api/journeys/${id}/cancel/`, { method: 'POST' })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? 'Could not cancel journey.')
      setNotice('Monitoring cancelled. You can restart it while the connection is still ahead.')
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not cancel journey.')
    }
  }

  const findAlternatives = async (id: string) => {
    setAlternativeLoading(old => ({ ...old, [id]: true }))
    setAlternativeErrors(old => ({ ...old, [id]: '' }))
    try {
      const response = await apiFetch(`${API}/api/journeys/${id}/alternatives/`)
      const body = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(body.detail ?? `Later-train search failed (HTTP ${response.status}).`)
      setAlternatives(old => ({ ...old, [id]: Array.isArray(body.alternatives) ? body.alternatives : [] }))
    } catch (e) {
      setAlternativeErrors(old => ({ ...old, [id]: e instanceof Error ? e.message : 'Could not search later trains.' }))
    } finally {
      setAlternativeLoading(old => ({ ...old, [id]: false }))
    }
  }

  const field = (key: keyof typeof blank, label: string, type = 'text', placeholder?: string) => <label className="form-field" key={key}><span>{label}</span><input required type={type} inputMode={type === 'number' ? 'numeric' : undefined} placeholder={placeholder} value={form[key]} onChange={e => setForm({ ...form, [key]: type === 'number' ? Number(e.target.value) : e.target.value })}/></label>
  const setTransferStation = (value: string) => setForm(old => ({ ...old, train1_to: value, train2_from: value, junction_station: value }))
  const openPlanner = () => { setError(''); setForm(old => ({ ...old, preferred_buffer_minutes: preferences.default_buffer_minutes })); setCreating(true) }

  return <main className="app-shell">
    <aside className="sidebar">
      <a className="brand" href="#"><span className="brand-mark"><ShieldCheck size={19}/></span><span>rakshak<span className="brand-period">.</span></span></a>
      <div className="workspace-label">YOUR SPACE</div>
      <nav aria-label="Your journeys">
        <button className={`nav-item ${activeTab === 'journeys' ? 'active' : ''}`} onClick={() => setActiveTab('journeys')}><TrainFront size={17}/> My journeys <span className="nav-count">{journeys.filter(j => !['completed','cancelled'].includes(j.status)).length}</span></button>
        <button className={`nav-item ${activeTab === 'past' ? 'active' : ''}`} onClick={() => setActiveTab('past')}><Clock3 size={17}/> Past journeys</button>
        <button className={`nav-item ${activeTab === 'notifications' ? 'active' : ''}`} onClick={() => setActiveTab('notifications')}><Bell size={17}/> Notifications</button>
      </nav>
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><ShieldCheck size={17}/></div><strong>A little more peace<br/>of mind.</strong><p>We’ll keep an eye on your connection while you focus on the journey.</p></div><div className="profile"><div className="avatar">R</div><div><strong>Rakshak</strong><small>Journey guardian</small></div></div></div>
    </aside>

    <section className="main-area">
      <header className="topbar"><div className="breadcrumb">My journeys <span>/</span> <strong>{activeTab === 'past' ? 'Past journeys' : activeTab === 'notifications' ? 'Notifications' : 'Overview'}</strong></div><button className="share-button" disabled={!journeys.length} onClick={() => journeys[0] && void share(journeys[0].share_token)}><UsersRound size={16}/> Share latest journey</button></header>
      <div className="content">
        <div className="page-heading"><div><h1>{activeTab === 'past' ? 'Past journeys' : activeTab === 'notifications' ? 'Notifications' : 'Your journeys'}</h1><p className="subheading">{activeTab === 'past' ? 'Review how each connection ended.' : activeTab === 'notifications' ? 'Choose how Rakshak keeps you informed.' : 'See your transfer window, live status, and what to do next.'}</p></div>{activeTab !== 'notifications' && <button className="primary-button" onClick={openPlanner}><Plus size={17}/> Plan a journey</button>}</div>

        {activeTab === 'notifications' ? <section className="notifications-panel"><div className="help-icon"><Bell size={18}/></div><h2>Journey settings</h2><p>Choose a default transfer buffer, how early you want alerts, and whether you want optional email updates.</p>{preferencesLoading ? <div className="loading-state" role="status"><span className="loading-dot"/>Loading your settings…</div> : <form className="settings-form" onSubmit={savePreferences}><label>Default transfer buffer (minutes)<input type="number" min="0" max="240" value={preferences.default_buffer_minutes} onChange={e => setPreferences({ ...preferences, default_buffer_minutes: Number(e.target.value) })}/><small>Prefilled on your next plan. You can change the buffer for any journey.</small></label><label>When should Rakshak alert you?<select value={preferences.alert_aggressiveness} onChange={e => setPreferences({ ...preferences, alert_aggressiveness: e.target.value as Preferences['alert_aggressiveness'] })}><option value="early">Early · include tight connections</option><option value="balanced">Balanced · alert when risk is high</option><option value="critical">Critical only · alert when a miss is likely</option></select></label><label>Email address for alerts<input type="email" autoComplete="email" value={preferences.notification_email} onChange={e => setPreferences({ ...preferences, notification_email: e.target.value })} placeholder="you@example.com"/></label><label className="preference-checkbox"><input type="checkbox" checked={preferences.email_alerts_enabled} onChange={e => setPreferences({ ...preferences, email_alerts_enabled: e.target.checked })}/><span>Email me when risk escalates for one of my journeys. You’ll need to confirm the email from Amazon SNS before alerts begin.</span></label><button className="primary-button" disabled={preferencesSaving}>{preferencesSaving ? 'Saving settings…' : 'Save settings'}</button>{preferencesMessage && <p className={preferencesMessage.startsWith('Settings saved') ? 'settings-success' : 'form-error'} role="status">{preferencesMessage}</p>}{preferences.email_alerts_enabled && preferences.email_status === 'confirmed' && <p className="settings-success">Email alerts are confirmed and filtered to your journeys.</p>}</form>}<p className="muted-label">Email is optional. SMS and WhatsApp are off to avoid per-message charges. After changing alert timing, refresh monitoring on active journeys.</p></section> : <>
          {error && journeys.length > 0 && <div className="error-banner" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss"><X size={14}/></button></div>}
          {notice && <div className="notice-banner" role="status">{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={14}/></button></div>}
          <div className="section-title"><h2>{activeTab === 'past' ? 'Past journeys' : 'Journeys'} <span className="live-dot"/></h2><span className="muted-label">{visibleJourneys.length} {visibleJourneys.length === 1 ? 'journey' : 'journeys'}</span></div>
          {activeTab === 'journeys' && accuracy && <div className="accuracy-summary"><span>{accuracy.completed_journeys} {accuracy.completed_journeys === 1 ? 'journey completed' : 'journeys completed'}</span><strong>{accuracy.accuracy_percent === null ? 'Prediction accuracy appears after you finish a journey' : `${accuracy.accuracy_percent}% prediction accuracy`}</strong></div>}
          {activeTab === 'journeys' && visibleJourneys.some(j => ['watching','tight','high_risk','missed','safe'].includes(j.status)) && <div className="active-priority-note"><TrainFront size={15}/><span>Your active connection is shown first.</span></div>}
          {loading ? <div className="loading-state" role="status"><span className="loading-dot"/>Loading your journeys…</div> : error && journeys.length === 0 ? <div className="empty-state error-state"><div className="help-icon"><ShieldCheck size={18}/></div><strong>We couldn’t load your journeys</strong><p>{error} Your saved journeys have not been changed.</p><button className="primary-button" onClick={() => void refresh()}>Try again</button></div> : visibleJourneys.length === 0 ? <div className="empty-state"><div className="help-icon"><TrainFront size={18}/></div><strong>{activeTab === 'past' ? 'No past journeys yet' : 'No journeys yet'}</strong><p>{activeTab === 'past' ? 'Finished journeys and cancellations will appear here.' : 'Plan your two trains and transfer point. Rakshak will keep the details together.'}</p>{activeTab === 'journeys' && <button className="primary-button" onClick={openPlanner}><Plus size={16}/> Plan your first journey</button>}</div> : visibleJourneys.map(j => {
            const active = ['watching','tight','high_risk','missed','safe'].includes(j.status)
            const cancelled = j.status === 'cancelled'
            const completed = j.status === 'completed'
            const canRestart = cancelled && new Date(j.train2_scheduled_departure).getTime() > Date.now()
            const report = accuracy?.reports?.find(row => row.journey_id === j.id)
            const risk = risks[j.id]
            const level = risk?.risk_level ?? 'unknown'
            const transferMinutes = Math.max(0, Math.round((new Date(j.train2_scheduled_departure).getTime() - new Date(j.train1_scheduled_arrival).getTime()) / 60000))
            const transferWindow = `${Math.floor(transferMinutes / 60)}h ${String(transferMinutes % 60).padStart(2, '0')}m`
            const fallback = cancelled ? 'Monitoring is cancelled. Restart it if the connection has not left yet.' : active && riskLoading[j.id] ? 'Checking your connection status…' : active ? 'Monitoring is on. We’ll check train status after the first train leaves its origin.' : 'Start monitoring to check this connection.'
            const delayText = risk?.source === 'railcore' && risk.live_state?.current_delay_minutes !== undefined ? `${risk.live_state.current_delay_minutes} min reported delay` : 'No current delay available'
            return <article className="journey-card" key={j.id}>
              <div className="card-top"><span className={`journey-status status-${j.status}`}><span className="status-dot"/>{statusLabel(j.status)}</span><div className="card-actions">
                {!completed && <button className="start-button" disabled={cancelled && !canRestart} onClick={() => void start(j.id)}>{active ? 'Refresh monitoring' : cancelled ? canRestart ? 'Restart monitoring' : 'Connection passed' : 'Start monitoring'}</button>}
                <button className="start-button" onClick={() => void share(j.share_token)}>Share status</button>
                {active && <><button className="start-button" onClick={() => void finish(j.id)}>Finish</button><button className="start-button" onClick={() => void cancel(j.id)}>Cancel</button></>}
              </div></div>
              <div className="route-row"><div className="station"><span className="station-kicker">ARRIVING · TRAIN {j.train1_number}</span><span className="station-time">{formatTime(j.train1_scheduled_arrival)}</span><strong>{j.train1_to}</strong><span className="station-code">From {j.train1_from} · leaves {formatTime(j.train1_scheduled_departure)}</span></div><div className="route-track"><span className="track-line"/><TrainFront size={17}/><span className="track-duration">TRANSFER</span></div><div className="station right"><span className="station-kicker">ONWARD · TRAIN {j.train2_number}</span><span className="station-time">{formatTime(j.train2_scheduled_departure)}</span><strong>{j.train2_to}</strong><span className="station-code">From {j.train2_from} · scheduled</span></div></div>
              <div className="connection-strip"><div className="transfer-icon"><ArrowUpRight size={17}/></div><div className="transfer-copy"><strong>Change trains at {j.junction_station}</strong><small>Arrives {formatDate(j.train1_scheduled_arrival)} · next train leaves {formatDate(j.train2_scheduled_departure)}</small></div><div className="buffer-status"><strong>{transferWindow}</strong><small>scheduled window</small><span className="preferred-buffer">You prefer {j.preferred_buffer_minutes} min</span></div></div>
              {activeTab === 'past' && <div className="report-panel"><strong>Journey outcome</strong>{report ? <><p>You recorded: {report.actual_outcome === 'connection_made' ? 'Connection made' : 'Connection missed'} · Rakshak’s estimate: {report.predicted_outcome === 'prediction_unavailable' ? 'Unavailable' : report.predicted_outcome === 'connection_made' ? 'Connection made' : 'Connection missed'}</p><small>{report.predicted_outcome === 'prediction_unavailable' ? 'No prediction was available for comparison.' : report.was_correct ? 'The estimate matched the recorded outcome.' : 'The estimate differed from the recorded outcome.'}</small></> : <p>Monitoring was cancelled, so no trip outcome was recorded.</p>}</div>}
              {!completed && <div className="risk-panel">
                <div className="risk-heading"><div><span className={`risk-badge ${level}`}>{risk ? statusLabel(level) : 'Risk check pending'}</span><small className="risk-caption">Connection risk estimate</small></div><strong>{risk?.risk_score ?? '—'}<small>/100</small></strong></div>
                <p className="risk-action">{riskErrors[j.id] || risk?.recommended_action || fallback}</p>
                {riskErrors[j.id] && active && <button className="start-button" onClick={() => void refreshRisk(j.id)} disabled={riskLoading[j.id]}>{riskLoading[j.id] ? 'Checking…' : 'Try risk check again'}</button>}
                <div className={`data-status data-${risk?.source ?? 'pending'}`}><span className="status-dot"/><span>{sourceLabel(risk?.source)}</span><span className="data-detail">{delayText} · Confidence {risk?.confidence ?? 'not available'}</span></div>
                {risk?.source !== 'railcore' && <small className="risk-note">Risk is an estimate. Confirm train information with the railway, especially when data is unavailable or old.</small>}
                {active && risk && ['tight','high_risk','missed'].includes(risk.risk_level) && <div className="alternative-search"><button className="start-button" onClick={() => void findAlternatives(j.id)} disabled={alternativeLoading[j.id]}>{alternativeLoading[j.id] ? 'Looking for later trains…' : 'Find later trains'}</button>{alternativeErrors[j.id] && <p className="alternative-error" role="alert">{alternativeErrors[j.id]}</p>}{alternatives[j.id] && <div className="alternative-results">{alternatives[j.id].length ? alternatives[j.id].map(option => <div className="alternative-row" key={option.train_number}><div><strong>{option.train_name} · {option.train_number}</strong><small>{option.from_station_name} to {option.to_station_name} · {option.classes.join(', ') || 'Class details unavailable'}</small></div><span>{formatTime(option.departure_at)}{option.arrival_time ? ` → ${option.arrival_time}` : ''}</span></div>) : <p>No later reserved train was found for this route and date.</p>}<small>These are timetable suggestions, not a ticket or seat guarantee. Confirm details before changing plans.</small></div>}</div>}
                {import.meta.env.DEV && <div className="simulate-row"><label>Demo delay (min)<input aria-label={`Demo delay for train ${j.train1_number}`} type="number" min="0" max="1440" value={delays[j.id] ?? '0'} onChange={e => setDelays({ ...delays, [j.id]: e.target.value })}/></label><button className="start-button" onClick={() => void simulate(j.id)}>Update test risk</button></div>}
              </div>}
              <div className="card-footer"><div className="freshness">Planned {formatDate(j.created_at)}</div><span className="details-button">{risk?.live_state?.updated_at ? `Last status ${formatDate(risk.live_state.updated_at)}` : active ? 'Monitoring is on' : completed ? 'Journey completed' : cancelled ? 'Monitoring cancelled' : 'Start monitoring when ready'} <ArrowUpRight size={14}/></span></div>
            </article>
          })}
        </>}
        <footer className="page-footer"><span>Made for the moments between trains.</span><span>Risk estimates are advisory; live status can be delayed or unavailable.</span></footer>
      </div>
    </section>

    {creating && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setCreating(false) }}><section className="journey-modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"><div className="modal-heading"><div><h2 id="modal-title">Add your two trains</h2><p>We’ll watch the time between your arrival and next departure.</p></div><button className="close-button" onClick={() => setCreating(false)} aria-label="Close"><X size={18}/></button></div>
      <form onSubmit={submit}>{error && <div className="form-error" role="alert">{error}</div>}<div className="journey-timing-note"><strong>Have your train numbers and timetable ready.</strong><span>Enter scheduled times in India time (IST). For an overnight train, use the date it leaves its first station.</span></div>
        <section className="form-section"><div className="form-section-heading"><span>1</span><div><h3>Train to your transfer</h3><p>Where this train starts and when you reach the transfer station.</p></div></div><div className="form-grid">{field('train1_number','Train number','text','e.g. 12951')}{field('train1_from','Starting station','text','New Delhi (NDLS)')}{field('train1_scheduled_departure','Scheduled departure (IST)','datetime-local')}{field('train1_scheduled_arrival','Arrival at transfer (IST)','datetime-local')}</div></section>
        <section className="form-section"><div className="form-section-heading"><span>2</span><div><h3>Train from your transfer</h3><p>Enter your next train and final destination.</p></div></div><div className="form-grid">{field('train2_number','Train number','text','e.g. 12628')}{field('train2_to','Final destination','text','Chennai Central (MAS)')}{field('train2_scheduled_departure','Scheduled departure (IST)','datetime-local')}</div></section>
        <section className="form-section transfer-section"><div className="form-section-heading"><span><ArrowUpRight size={14}/></span><div><h3>Your transfer</h3><p>Enter this station once; Rakshak uses it for both trains.</p></div></div><div className="form-grid"><label className="form-field"><span>Transfer station</span><input required type="text" placeholder="Bhopal Junction (BPL)" value={form.junction_station} onChange={e => setTransferStation(e.target.value)}/><small>Include the station code in brackets, such as (BPL).</small></label>{field('preferred_buffer_minutes','Preferred minimum buffer (minutes)','number')}<p className="buffer-help">This is your preferred minimum time after the scheduled arrival. Train and station details are not filled automatically yet.</p></div></section>
        <div className="modal-actions"><button type="button" className="cancel-button" onClick={() => setCreating(false)}>Cancel</button><button className="primary-button" disabled={saving}>{saving ? 'Saving journey…' : 'Create journey'}</button></div>
      </form></section></div>}

    {finishing && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget && !finishingSave) setFinishing(null) }}><section className="journey-modal finish-modal" role="dialog" aria-modal="true" aria-labelledby="finish-title"><div className="modal-heading"><div><h2 id="finish-title">Did you make the connection?</h2><p>Tell Rakshak what happened. This helps compare the estimate with your actual journey.</p></div><button className="close-button" onClick={() => setFinishing(null)} aria-label="Close" disabled={finishingSave}><X size={18}/></button></div>{finishError && <div className="form-error" role="alert">{finishError}</div>}<div className="finish-options"><button className="primary-button" disabled={finishingSave} onClick={() => void submitFinish('connection_made')}>{finishingSave ? 'Saving…' : 'Yes, I made the connection'}</button><button className="cancel-button" disabled={finishingSave} onClick={() => void submitFinish('connection_missed')}>No, I missed the connection</button></div><button className="finish-dismiss" disabled={finishingSave} onClick={() => setFinishing(null)}>Keep journey open</button></section></div>}
  </main>
}

export default function App() {
  const match = location.pathname.match(/^\/live\/([0-9a-f-]{36})\/?$/i)
  return match ? <PublicShare token={match[1]} /> : <AuthGate><Workspace /></AuthGate>
}
