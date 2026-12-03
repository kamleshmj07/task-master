import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * Load data on mount and on demand; screens call `reload` after changes.
 * Only the latest load is kept, so a slow answer for an old `load` (say, the
 * previous day) never overwrites a newer one.
 */
export function useResource<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const latest = useRef(0)

  // Starts a load; its answer is applied later, and only if no newer load began.
  const reload = useCallback(() => {
    const request = ++latest.current
    return load().then(
      (value) => {
        if (request !== latest.current) return
        setData(value)
        setError(null)
      },
      (caught: unknown) => {
        if (request !== latest.current) return
        setError(caught instanceof Error ? caught.message : 'Could not load data')
      },
    )
  }, [load])

  useEffect(() => {
    void reload()
  }, [reload])

  return { data, error, reload }
}
