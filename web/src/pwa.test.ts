/// <reference types="node" />
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

// The home screen app is plain files (manifest, icons, opening screens) that
// no component test touches. These checks catch a renamed or missing file,
// which would otherwise only show as a blank icon on someone's phone.
// Vitest runs in the web workspace, so paths start from web/.
const web = (path: string) => resolve(process.cwd(), path)
const publicFile = (url: string) => web(`public${url}`)
const indexHtml = readFileSync(web('index.html'), 'utf8')

interface ManifestIcon {
  src: string
  sizes: string
  purpose: string
}
const manifest = JSON.parse(readFileSync(publicFile('/manifest.webmanifest'), 'utf8')) as {
  name: string
  display: string
  start_url: string
  background_color: string
  theme_color: string
  icons: ManifestIcon[]
}

/** Width and height from a PNG's header. */
function pngSize(path: string): [number, number] {
  const header = readFileSync(path).subarray(16, 24)
  return [header.readUInt32BE(0), header.readUInt32BE(4)]
}

describe('home screen app', () => {
  it('opens full screen at the start page with the app colours', () => {
    expect(manifest).toMatchObject({
      name: 'Task Master',
      display: 'standalone',
      start_url: '/',
      background_color: '#1e1f24',
      theme_color: '#19191d',
    })
  })

  it('lists icons that exist at their stated sizes, including a maskable one', () => {
    for (const icon of manifest.icons) {
      const [width, height] = pngSize(publicFile(icon.src))
      expect(`${width}x${height}`).toBe(icon.sizes)
    }
    expect(manifest.icons.some((icon) => icon.purpose === 'maskable')).toBe(true)
  })

  it('links the manifest, the iPhone icon and the status bar style from the page', () => {
    expect(indexHtml).toContain('<link rel="manifest" href="/manifest.webmanifest" />')
    expect(indexHtml).toContain('name="apple-mobile-web-app-status-bar-style" content="black-translucent"')
    const [width, height] = pngSize(publicFile('/icons/apple-touch-icon.png'))
    expect([width, height]).toEqual([180, 180])
  })

  it('gives every opening screen a file of exactly the size its media query asks for', () => {
    const links = [
      ...indexHtml.matchAll(
        /device-width: (\d+)px\) and \(device-height: (\d+)px\) and \(-webkit-device-pixel-ratio: (\d)\)[^"]*" href="([^"]+)"/g,
      ),
    ]
    expect(links.length).toBeGreaterThanOrEqual(10)
    for (const [, width, height, ratio, href] of links) {
      expect(existsSync(publicFile(href!))).toBe(true)
      expect(pngSize(publicFile(href!))).toEqual([Number(width) * Number(ratio), Number(height) * Number(ratio)])
    }
  })
})
