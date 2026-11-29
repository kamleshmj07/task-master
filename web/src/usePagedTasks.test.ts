import type { TaskRead } from '@task-master/api-client'
import { act, renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { makeTask } from '@/test/fixtures'
import { mockApi, ok } from '@/test/mockApi'
import { PAGE_SIZE, type TaskView, usePagedTasks } from '@/usePagedTasks'

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  api: (await import('@/test/mockApi')).mockApi,
}))

interface Query {
  view: TaskView
  offset: number
}

const tasksIn = (view: TaskView, count: number, from = 0): TaskRead[] =>
  Array.from({ length: count }, (_, index) =>
    makeTask({ id: `${view}-${from + index}`, title: `${view} ${from + index}` }),
  )

beforeEach(() => {
  mockApi.GET.mockReset()
})

describe('usePagedTasks', () => {
  it('ignores a reload for the old view that answers after the new view', async () => {
    let releaseOld!: () => void
    const oldViewHeld = new Promise<void>((resolve) => {
      releaseOld = resolve
    })
    let held = false
    mockApi.GET.mockImplementation(async (path: string, options?: { params: { query: Query } }) => {
      if (path === '/tasks/counts') return ok({ scheduled: 1, review: 0, someday: 1, done: 0 })
      const view = options?.params.query.view
      // Hold the second scheduled fetch: the stale reload.
      if (view === 'scheduled' && held) await oldViewHeld
      if (view === 'scheduled') held = true
      return ok(view === undefined ? [] : tasksIn(view, 1))
    })
    const { result, rerender } = renderHook(({ view }) => usePagedTasks(view, 'all'), {
      initialProps: { view: 'scheduled' as TaskView },
    })
    await waitFor(() => expect(result.current.tasks?.[0]?.id).toBe('scheduled-0'))

    // Like TasksScreen's onCreated: the reload starts with the old view, and
    // the new view renders right after.
    const reloading = result.current.reload()
    rerender({ view: 'someday' })
    await waitFor(() => expect(result.current.tasks?.[0]?.id).toBe('someday-0'))
    await act(async () => {
      releaseOld()
      await reloading
    })

    expect(result.current.tasks?.[0]?.id).toBe('someday-0')
  })

  it('fetches the next page only once when Load more is clicked twice', async () => {
    mockApi.GET.mockImplementation((path: string, options?: { params: { query: Query } }) => {
      if (path === '/tasks/counts') return ok({ scheduled: 60, review: 0, someday: 0, done: 0 })
      const offset = options?.params.query.offset ?? 0
      return ok(offset === 0 ? tasksIn('scheduled', PAGE_SIZE) : tasksIn('scheduled', 10, offset))
    })
    const { result } = renderHook(() => usePagedTasks('scheduled', 'all'))
    await waitFor(() => expect(result.current.tasks).toHaveLength(PAGE_SIZE))

    await act(async () => {
      await Promise.all([result.current.loadMore(), result.current.loadMore()])
    })

    expect(result.current.tasks).toHaveLength(60)
  })
})
