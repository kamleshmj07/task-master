import { type FormEvent, useEffect, useState } from 'react'

import { api } from '@/api'
import { useAuth } from '@/authContext'
import { Field } from '@/components/Field'
import { InfoTip } from '@/components/InfoTip'
import { PasswordInput } from '@/components/PasswordInput'
import { LegalLinks } from '@/screens/LegalScreen'
import { CodeForm, ForgotForm, NewPasswordForm, ResetExpired } from '@/screens/PasswordReset'

type Mode = 'login' | 'register' | 'forgot' | 'sent' | 'checking' | 'reset' | 'expired'

const RESET_LINK = /^#reset=([\w-]+)$/

/** The token of a reset link (`/#reset=…`) the page was opened with. */
function linkToken(): string | null {
  return RESET_LINK.exec(window.location.hash)?.[1] ?? null
}

/** Sign in, create an account, or reset a forgotten password. */
export function AuthScreen() {
  const { login, register } = useAuth()
  const [resetToken, setResetToken] = useState<string | null>(linkToken)
  const [mode, setMode] = useState<Mode>(() => (resetToken ? 'checking' : 'login'))
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [resetAvailable, setResetAvailable] = useState(false)
  // The code flow knows whose password it is; a link opened cold does not.
  const [resetEmail, setResetEmail] = useState<string | null>(null)

  useEffect(() => {
    void api.GET('/auth/password-reset').then(({ data }) => setResetAvailable(data?.available ?? false))
  }, [])

  useEffect(() => {
    const token = linkToken()
    if (!token) return
    // Keep the token out of the address bar, history and bookmarks.
    window.history.replaceState(null, '', window.location.pathname + window.location.search)
    void api.POST('/auth/password-reset/check', { body: { token } }).then(({ error: failure }) => {
      setMode(failure ? 'expired' : 'reset')
    })
  }, [])

  function show(next: Mode) {
    setError(null)
    setNotice(null)
    setMode(next)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    const action = mode === 'login' ? login : register
    setError(await action(email, password))
    setBusy(false)
  }

  function handleResetDone() {
    setResetToken(null)
    setPassword('')
    if (resetEmail) setEmail(resetEmail)
    show('login')
    setNotice('Password changed. Sign in with your new password.')
  }

  return (
    <main className="auth">
      <h1>Task Master</h1>
      <p className="muted">Goal-driven tasks that beat procrastination.</p>
      {mode === 'checking' && <p className="muted">Checking your reset link…</p>}
      {mode === 'forgot' && (
        <ForgotForm email={email} onEmailChange={setEmail} onSent={() => show('sent')} onBack={() => show('login')} />
      )}
      {mode === 'sent' && (
        <CodeForm
          email={email}
          onToken={(token) => {
            setResetToken(token)
            setResetEmail(email)
            show('reset')
          }}
          onInvalid={() => show('expired')}
          onBack={() => show('login')}
        />
      )}
      {mode === 'reset' && resetToken && (
        <NewPasswordForm
          token={resetToken}
          email={resetEmail}
          onDone={handleResetDone}
          onInvalid={() => show('expired')}
        />
      )}
      {mode === 'expired' && <ResetExpired onRetry={() => show('forgot')} onBack={() => show('login')} />}
      {(mode === 'login' || mode === 'register') && (
        <SignInForm
          mode={mode}
          email={email}
          password={password}
          error={error}
          notice={notice}
          busy={busy}
          canReset={resetAvailable}
          onEmailChange={setEmail}
          onPasswordChange={setPassword}
          onSubmit={handleSubmit}
          onForgot={() => show('forgot')}
          onSwitch={() => show(mode === 'login' ? 'register' : 'login')}
        />
      )}
      <LegalLinks />
    </main>
  )
}

function SignInForm({
  mode,
  email,
  password,
  error,
  notice,
  busy,
  canReset,
  onEmailChange,
  onPasswordChange,
  onSubmit,
  onForgot,
  onSwitch,
}: {
  mode: 'login' | 'register'
  email: string
  password: string
  error: string | null
  notice: string | null
  busy: boolean
  canReset: boolean
  onEmailChange: (email: string) => void
  onPasswordChange: (password: string) => void
  onSubmit: (event: FormEvent) => void
  onForgot: () => void
  onSwitch: () => void
}) {
  const isLogin = mode === 'login'
  const forgot =
    isLogin && canReset ? (
      <button type="button" className="link" onClick={onForgot}>
        Forgot password?
      </button>
    ) : undefined
  return (
    <form className="card stack" onSubmit={onSubmit}>
      {notice && (
        <p role="status" className="notice">
          {notice}
        </p>
      )}
      <h2>{isLogin ? 'Sign in' : 'Create account'}</h2>
      <label>
        Email
        <input
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => onEmailChange(event.target.value)}
        />
      </label>
      <Field label="Password" action={forgot}>
        {(id) => (
          <PasswordInput
            id={id}
            autoComplete={isLogin ? 'current-password' : 'new-password'}
            required
            autoFocus={notice !== null}
            {...(isLogin ? {} : { minLength: 12 })}
            maxLength={128}
            value={password}
            onChange={(event) => onPasswordChange(event.target.value)}
          />
        )}
      </Field>
      {!isLogin && (
        <div className="row">
          <span className="muted small">Password rules</span>
          <InfoTip label="Password rules">
            At least 12 characters, and it must not contain the name part of your email.
          </InfoTip>
        </div>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!isLogin && (
        <p className="muted small">
          By creating an account you agree to the <a href="#terms">Terms</a> and the{' '}
          <a href="#privacy">Privacy policy</a>.
        </p>
      )}
      <button type="submit" className="primary" disabled={busy}>
        {isLogin ? 'Sign in' : 'Create account'}
      </button>
      <button type="button" className="link" onClick={onSwitch}>
        {isLogin ? 'New here? Create an account' : 'Have an account? Sign in'}
      </button>
    </form>
  )
}
