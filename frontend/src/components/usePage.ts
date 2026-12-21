import { useCallback, useEffect, useState } from 'react'

import { errorText } from '../api/errors'

export type Loaded<T> =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  // `stale`: the last refresh failed and the page shown is the one read before it.
  | { status: 'ready'; page: T; stale: string | null }

export type PageLoader<T> = {
  state: Loaded<T>
  // Shows "loading" and reads again: a retry after an error.
  reload: () => void
  // Reads again in place, the rows stay on screen: polling and "Обновить".
  refresh: () => void
}

// One page of a backend list. `load` comes from useCallback: new inputs (token, offset, id) start from "loading".
export function usePage<T>(load: () => Promise<T>): PageLoader<T> {
  const [state, setState] = useState<Loaded<T>>({ status: 'loading' })
  const [version, setVersion] = useState(0)
  // Wrapped: useState and its setter would call a bare function as an initializer or an updater.
  const [current, setCurrent] = useState(() => load)
  if (current !== load) {
    setCurrent(() => load)
    setState({ status: 'loading' })
  }

  useEffect(() => {
    let ignore = false
    load().then(
      (page) => !ignore && setState({ status: 'ready', page, stale: null }),
      (error: unknown) => {
        if (ignore) return
        const message = errorText(error)
        setState((prev) => (prev.status === 'ready' ? { ...prev, stale: message } : { status: 'error', message }))
      },
    )
    return () => {
      ignore = true
    }
  }, [load, version])

  const reload = useCallback(() => {
    setState({ status: 'loading' })
    setVersion((n) => n + 1)
  }, [])
  const refresh = useCallback(() => setVersion((n) => n + 1), [])

  return { state, reload, refresh }
}
