import { type ReactNode, useEffect, useId, useRef } from 'react'

interface ModalProps {
  title: string
  onClose: () => void
  children: ReactNode
}

/**
 * Accessible dialog over a dimmed page: focuses itself on open, closes on
 * Escape or a click on the backdrop, and restores focus when it closes.
 */
export function Modal({ title, onClose, children }: ModalProps) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null
    dialogRef.current?.focus()
    return () => opener?.focus()
  }, [])

  useEffect(() => followKeyboard(dialogRef.current), [])

  return (
    <div
      className="overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        ref={dialogRef}
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onKeyDown={(event) => {
          if (event.key === 'Escape') onClose()
        }}
      >
        <div className="row between nowrap dialog-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="ghost icon" aria-label="Close" onClick={onClose}>
            <CloseIcon />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

/**
 * Keep the dialog above an on-screen keyboard. iPhones cover the page with the
 * keyboard instead of shrinking it, so `--keyboard-inset` says how much is
 * covered, and the focused field is scrolled back into view. Returns the
 * clean-up for `useEffect`.
 */
function followKeyboard(dialog: HTMLElement | null): (() => void) | undefined {
  const viewport = window.visualViewport
  if (!viewport || !dialog) return undefined
  const root = document.documentElement
  function handleResize() {
    if (!viewport) return
    const covered = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop)
    root.style.setProperty('--keyboard-inset', `${Math.round(covered)}px`)
    const focused = document.activeElement
    // A field inside the dialog; the dialog itself has focus when it opens.
    if (covered > 0 && focused instanceof HTMLElement && focused !== dialog && dialog?.contains(focused)) {
      focused.scrollIntoView({ block: 'nearest' })
    }
  }
  viewport.addEventListener('resize', handleResize)
  return () => {
    viewport.removeEventListener('resize', handleResize)
    root.style.removeProperty('--keyboard-inset')
  }
}

export function CloseIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  )
}
