/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

// The privacy policy names every service that sees visitors. The font used to
// come from Google Fonts; it is now bundled, and these checks keep it so.
// Vitest runs in the web workspace, so paths start from web/.
const indexHtml = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
const mainTsx = readFileSync(resolve(process.cwd(), 'src/main.tsx'), 'utf8')
const vercel = JSON.parse(readFileSync(resolve(process.cwd(), '../vercel.json'), 'utf8')) as {
  services: { web: { headers: { headers: { key: string; value: string }[] }[] } }
}
const csp =
  vercel.services.web.headers[0]?.headers.find((header) => header.key === 'Content-Security-Policy')?.value ?? ''

describe('self-hosted font', () => {
  it('loads nothing from Google Fonts', () => {
    expect(indexHtml).not.toMatch(/fonts\.(googleapis|gstatic)\.com/)
    expect(csp).not.toMatch(/fonts\.(googleapis|gstatic)\.com/)
  })

  it('bundles the font and allows only our own fonts and styles', () => {
    expect(mainTsx).toContain("import '@fontsource/atkinson-hyperlegible-next/400.css'")
    expect(csp).toContain("font-src 'self';")
    expect(csp).toContain("style-src 'self';")
  })
})
