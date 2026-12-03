/** Shown instead of a blank page when the app crashes: one way back. */
export function CrashScreen() {
  return (
    <main className="auth stack" role="alert">
      <h1>Something went wrong</h1>
      <p className="muted">
        Task Master hit an unexpected problem. Your tasks are safe: reload to carry on where you left off.
      </p>
      <div>
        <button type="button" className="primary" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    </main>
  )
}
