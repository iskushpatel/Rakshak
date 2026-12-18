import { FormEvent, ReactNode, useEffect, useState } from 'react'
import { confirmSignUp, fetchAuthSession, signIn, signOut, signUp } from 'aws-amplify/auth'
import { authEnabled } from './auth'
import { ShieldCheck } from 'lucide-react'

export function AuthGate({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(!authEnabled)
  const [authenticated, setAuthenticated] = useState(false)
  const [mode, setMode] = useState<'sign-in' | 'sign-up' | 'confirm'>('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!authEnabled) return
    fetchAuthSession().then(s => setAuthenticated(Boolean(s.tokens?.accessToken))).catch(() => setAuthenticated(false)).finally(() => setReady(true))
  }, [])

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError('')
    try {
      if (mode === 'sign-up') {
        const result = await signUp({ username: email.trim().toLowerCase(), password, options: { userAttributes: { email: email.trim().toLowerCase() } } })
        setMode(result.nextStep.signUpStep === 'CONFIRM_SIGN_UP' ? 'confirm' : 'sign-in')
      } else if (mode === 'confirm') {
        await confirmSignUp({ username: email.trim().toLowerCase(), confirmationCode: code.trim() }); setMode('sign-in')
      } else {
        const result = await signIn({ username: email.trim().toLowerCase(), password })
        if (result.isSignedIn) { setAuthenticated(true); location.reload() }
        else setError(`Additional sign-in step required: ${result.nextStep.signInStep.replace(/_/g, ' ').toLowerCase()}. Contact support to complete this step.`)
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'Sign-in failed. Please try again.') }
    finally { setBusy(false) }
  }

  if (!authEnabled) return <>{children}</>
  if (!ready) return <div className="auth-shell"><div className="auth-card">Checking your secure session…</div></div>
  if (authenticated) return <>{children}<button className="signout-button" onClick={async () => { await signOut(); setAuthenticated(false) }}>Sign out</button></>

  return <main className="auth-shell"><section className="auth-card"><div className="auth-brand"><span className="brand-mark"><ShieldCheck size={19}/></span><span>rakshak<span className="brand-period">.</span></span></div><div className="eyebrow">YOUR JOURNEY GUARDIAN</div><h1>{mode === 'sign-up' ? 'Create your account' : mode === 'confirm' ? 'Check your email' : 'Welcome back'}</h1><p>{mode === 'confirm' ? 'Enter the verification code we sent to your email.' : 'Sign in to securely manage your journeys.'}</p>
    <form onSubmit={submit} className="auth-form">{mode !== 'confirm' && <label>Email<input type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)}/></label>}{mode !== 'confirm' && <label>Password<input type="password" autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'} minLength={12} required value={password} onChange={e => setPassword(e.target.value)}/><small>Use at least 12 characters, with uppercase, lowercase, number, and symbol.</small></label>}{mode === 'confirm' && <label>Verification code<input inputMode="numeric" required value={code} onChange={e => setCode(e.target.value)}/></label>}{error && <div className="form-error" role="alert">{error}</div>}<button className="primary-button" disabled={busy}>{busy ? 'Please wait…' : mode === 'sign-up' ? 'Create account' : mode === 'confirm' ? 'Verify email' : 'Sign in'}</button></form>
    {mode !== 'confirm' && <button className="auth-switch" onClick={() => { setError(''); setMode(mode === 'sign-in' ? 'sign-up' : 'sign-in') }}>{mode === 'sign-in' ? 'New to Rakshak? Create an account' : 'Already have an account? Sign in'}</button>}
  </section></main>
}
