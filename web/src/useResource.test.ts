import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { useResource } from '@/useResource'

/** A promise the test settles by hand, to order responses. */
function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((settle) => {
    resolve = settle
  })
  return { promise, resolve }
}

describe('useResource', () => {
  it('keeps the newest load when an older one answers last', async () => {
    const first = deferred<string>()
    const second = deferred<string>()
    const { result, rerender } = renderHook(({ load }) => useResource(load), {
      initialProps: { load: () => first.promise },
    })
    rerender({ load: () => second.promise })

    await act(async () => {
      second.resolve('day 2')
      await second.promise
    })
    await act(async () => {
      first.resolve('day 1')
      await first.promise
    })

    await waitFor(() => expect(result.current.data).toBe('day 2'))
  })
})
