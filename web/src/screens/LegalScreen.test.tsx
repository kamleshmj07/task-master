import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { CONTACT_EMAIL, legalPageFromHash } from '@/legal'
import { LegalLinks, LegalScreen } from '@/screens/LegalScreen'
import { findA11yViolations } from '@/test/axe'

describe('legalPageFromHash', () => {
  it('knows the two legal pages', () => {
    expect(legalPageFromHash('#privacy')).toBe('privacy')
    expect(legalPageFromHash('#terms')).toBe('terms')
  })

  it('ignores app screens and other addresses', () => {
    expect(legalPageFromHash('#goals')).toBeNull()
    expect(legalPageFromHash('')).toBeNull()
    expect(legalPageFromHash('#privacy-x')).toBeNull()
  })
})

describe('LegalScreen', () => {
  it('shows the privacy policy with its contact address and focuses its heading', () => {
    render(<LegalScreen page="privacy" onClose={vi.fn()} />)

    const heading = screen.getByRole('heading', { level: 1, name: 'Privacy policy' })
    expect(heading).toHaveFocus()
    expect(screen.getByRole('heading', { name: 'Who helps run it' })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: CONTACT_EMAIL })[0]).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
  })

  it('shows the terms, which link to the privacy policy', () => {
    render(<LegalScreen page="terms" onClose={vi.fn()} />)

    expect(screen.getByRole('heading', { level: 1, name: 'Terms of use' })).toBeInTheDocument()
    expect(screen.getByText(/laws of India/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Privacy policy' })).toHaveAttribute('href', '#privacy')
  })

  it('goes back to the app', async () => {
    const onClose = vi.fn()
    render(<LegalScreen page="terms" onClose={onClose} />)

    await userEvent.click(screen.getByRole('link', { name: 'Back to the app' }))

    expect(onClose).toHaveBeenCalledOnce()
  })

  it.each(['privacy', 'terms'] as const)('has no accessibility violations on %s', async (page) => {
    const { container } = render(<LegalScreen page={page} onClose={vi.fn()} />)

    expect(await findA11yViolations(container)).toEqual([])
  })
})

describe('LegalLinks', () => {
  it('links to both pages and the contact address', () => {
    render(<LegalLinks />)

    expect(screen.getByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '#privacy')
    expect(screen.getByRole('link', { name: 'Terms' })).toHaveAttribute('href', '#terms')
    expect(screen.getByRole('link', { name: 'Contact' })).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
  })

  it('leaves out the page you are on', () => {
    render(<LegalLinks current="privacy" />)

    expect(screen.queryByRole('link', { name: 'Privacy' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Terms' })).toBeInTheDocument()
  })
})
