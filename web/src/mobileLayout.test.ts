/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

// jsdom does no layout, so this guards the phone rules in the stylesheet itself.
// Regression: on an iPhone the buttons or week dots beside a card's text kept
// their width and squeezed the text into a column a few letters wide.
// Read from disk: Vitest turns CSS imports (even `?raw`) into empty strings.
// Vitest runs in the web workspace, so paths start from web/.
const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8')

/** Every rule inside `@media (max-width: 720px)` blocks, joined. */
function phoneRules(): string {
  const blocks: string[] = []
  const marker = '@media (max-width: 720px) {'
  let from = css.indexOf(marker)
  while (from !== -1) {
    let depth = 0
    let end = from + marker.length - 1
    for (; end < css.length; end++) {
      if (css[end] === '{') depth++
      if (css[end] === '}' && --depth === 0) break
    }
    blocks.push(css.slice(from, end))
    from = css.indexOf(marker, end)
  }
  return blocks.join('\n').replace(/\s+/g, ' ')
}

describe('phone layout of cards', () => {
  const rules = phoneRules()

  it.each(['.task-head', '.goal-head', '.routine-due'])(
    '%s gives its text the remaining width as a grid column',
    (selector) => {
      const rule = new RegExp(`${selector.replace('.', '\\.')}[^{]*\\{[^}]*display: grid;[^}]*minmax\\(0, 1fr\\)`)
      expect(rules).toMatch(rule)
    },
  )

  it('puts task and goal actions on their own line under the text', () => {
    expect(rules).toMatch(/\.task-head > \.row, \.goal-head > \.row \{ grid-column: 2; \}/)
  })

  it('lets a routine title span past the week dots and streak', () => {
    expect(rules).toMatch(/\.routine-due > \.grow \{ grid-column: 2 \/ -1; \}/)
  })
})

describe('phone layout of Today and pop-ups', () => {
  const rules = phoneRules()
  const allRules = css.replace(/\s+/g, ' ')

  it('puts a task’s Steps button under its title on Today', () => {
    expect(rules).toMatch(/\.today-row \{ display: grid; grid-template-columns: auto minmax\(0, 1fr\);/)
    expect(rules).toMatch(/\.today-row > button \{ grid-column: 2;/)
  })

  it('keeps the next step’s text off the amber edge', () => {
    expect(rules).not.toMatch(/\.today-next,[^{]*\{[^}]*padding-left: 0/)
  })

  it('lets a long pop-up title wrap beside the close button', () => {
    expect(allRules).toMatch(/\.dialog-head h2 \{ flex: 1; min-width: 0;/)
  })

  it('keeps bottom sheets above the on-screen keyboard', () => {
    expect(rules).toMatch(/max-height: calc\(92dvh - var\(--keyboard-inset, 0px\)\)/)
  })
})
