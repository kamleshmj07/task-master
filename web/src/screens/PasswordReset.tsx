import { type FormEvent, type ReactNode, useState } from 'react'

import { api, errorMessage } from '@/api'
import { Field } from '@/components/Field'
import { PasswordInput } from '@/components/PasswordInput'

const PASSWORD_RULES = 'At least 12 characters, and it must not contain the name part of your email.'

function isInvalid(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'detail' in error && error.detail === 'RESET_INVALID'
}

function ErrorLine({ error }: { error: string | null }) {
  if (!error) return null
  return (
    <p role="alert" className="error">
      {error}
    </p>
  )
}

function BackToSignIn({ onBack }: { onBack: () => void }) {
  return (
    <button type="button" className="link" onClick={onBack}>
      Back to sign in
    </button>
  )
}

/** Ask for a reset email: a link and a 6-digit code. */
export function ForgotForm({
  email,
  onEmailChange,
  onSent,
  onBack,
}: {
  email: string
  onEmailChange: (email: string) => void
  onSent: () => void
  onBack: () => void
}) {
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    const { error: failure } = await api.POST('/auth/password-reset/request', { body: { email } })
    setBusy(false)
    if (failure) return setError(errorMessage(failure))
    onSent()
  }

  return (
    <form className="card stack" onSubmit={handleSubmit}>
      <h2>Reset your password</h2>
      <p>Enter your account's email. We'll send a link to choose a new password.</p>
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
      <ErrorLine error={error} />
      <button type="submit" className="primary" disabled={busy}>
        Send reset link
      </button>
      <BackToSignIn onBack={onBack} />
    </form>
  )
}

/** After the email went out: type its code, or use its link. */
export function CodeForm({
  email,
  onToken,
  onInvalid,
  onBack,
}: {
  email: string
  onToken: (token: string) => void
  onInvalid: () => void
  onBack: () => void
}) {
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setNotice(null)
    const { data, error: failure } = await api.POST('/auth/password-reset/code', {
      body: { email, code },
    })
    setBusy(false)
    if (data) return onToken(data.token)
    if (isInvalid(failure)) return onInvalid()
    setError(errorMessage(failure))
  }

  async function handleResend() {
    setError(null)
    const { error: failure } = await api.POST('/auth/password-reset/request', { body: { email } })
    if (failure) return setError(errorMessage(failure))
    setCode('')
    setNotice('A new code is on its way. Earlier codes and links no longer work.')
  }

  return (
    <form className="card stack" onSubmit={handleSubmit}>
      <span className="reset-icon" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <rect x="3" y="5" width="18" height="14" rx="2" />
          <path d="m3 7 9 6 9-6" />
        </svg>
      </span>
      <h2>Check your email</h2>
      <p>
        If an account uses <strong>{email}</strong>, an email is on its way. Type its 6-digit code here, or open its
        link.
      </p>
      <label>
        Code from the email
        <input
          className="code-input"
          inputMode="numeric"
          autoComplete="one-time-code"
          required
          pattern="\d{6}"
          maxLength={6}
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
        />
      </label>
      {notice && (
        <p role="status" className="notice">
          {notice}
        </p>
      )}
      <ErrorLine error={error} />
      <button type="submit" className="primary" disabled={busy || code.length !== 6}>
        Continue
      </button>
      <div className="row reset-links">
        <button type="button" className="link" onClick={() => void handleResend()}>
          Send a new code
        </button>
        <BackToSignIn onBack={onBack} />
      </div>
    </form>
  )
}

/** Choose the new password; saving it signs out every device. */
export function NewPasswordForm({
  token,
  email,
  onDone,
  onInvalid,
}: {
  token: string
  email: string | null
  onDone: () => void
  onInvalid: () => void
}) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    const { error: failure } = await api.POST('/auth/password-reset/confirm', { body: { token, password } })
    setBusy(false)
    if (!failure) return onDone()
    if (isInvalid(failure)) return onInvalid()
    setError(errorMessage(failure))
  }

  const forWhom: ReactNode = email ? (
    <>
      For <strong>{email}</strong>.{' '}
    </>
  ) : null
  return (
    <form className="card stack" onSubmit={handleSubmit}>
      <h2>Choose a new password</h2>
      <p>{forWhom}Saving it signs you out on every device.</p>
      <Field label="New password" info={PASSWORD_RULES}>
        {(id) => (
          <PasswordInput
            id={id}
            what="new password"
            autoComplete="new-password"
            required
            minLength={12}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        )}
      </Field>
      <ErrorLine error={error} />
      <button type="submit" className="primary" disabled={busy}>
        Save new password
      </button>
    </form>
  )
}

/** The code or link expired, was used, or had too many wrong codes. */
export function ResetExpired({ onRetry, onBack }: { onRetry: () => void; onBack: () => void }) {
  return (
    <section className="card stack" aria-labelledby="reset-expired">
      <h2 id="reset-expired">This reset no longer works</h2>
      <p role="alert" className="error">
        {errorMessage({ detail: 'RESET_INVALID' })}
      </p>
      <button type="button" className="primary" onClick={onRetry}>
        Send a new email
      </button>
      <BackToSignIn onBack={onBack} />
    </section>
  )
}
