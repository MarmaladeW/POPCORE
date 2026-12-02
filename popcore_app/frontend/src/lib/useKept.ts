import { useCallback, useEffect, useRef, useState } from 'react'
import { keepDrop, keepRead, keepWrite, type Kept } from './keep'

/**
 * Reads a screen's data and keeps the answer (lib/keep.ts). Every time the screen opens, or `key` or `bump` changes,
 * it asks again; while that runs, `data` is the answer kept for the same key and `refreshing` is true, so the screen
 * can say so. A failed read never passes the kept answer off as current: `data` is then empty and `earlier` has it.
 */
export function useKept<T>(key: string, load: (signal: AbortSignal) => Promise<T>, bump = 0) {
  const [turn, setTurn] = useState(0)
  const [answer, setAnswer] = useState<{ key: string; turn: number; bump: number; data?: T; error?: unknown }>()
  const loader = useRef(load)
  loader.current = load
  useEffect(() => {
    const controller = new AbortController()
    loader.current(controller.signal).then(data => {
      if (controller.signal.aborted) return
      keepWrite(key, data)
      setAnswer({ key, turn, bump, data })
    }, error => { if (!controller.signal.aborted) setAnswer({ key, turn, bump, error }) })
    return () => controller.abort()
  }, [key, turn, bump])
  const current = answer && answer.key === key && answer.turn === turn && answer.bump === bump ? answer : undefined
  const earlier: Kept<T> | undefined = current && !current.error ? undefined : keepRead<T>(key)
  /** Asks again. After a change that the kept answer does not show yet, pass true: the kept answer is let go first. */
  const reload = useCallback((afterChange = false) => {
    if (afterChange) keepDrop(key)
    setTurn(value => value + 1)
  }, [key])
  /** Puts an answer the screen worked out itself (a reorder, say) in place of the loaded one. */
  const set = useCallback((data: T) => {
    keepWrite(key, data)
    setAnswer(now => now && now.key === key ? { ...now, data, error: undefined } : now)
  }, [key])
  return {
    data: current ? current.data : earlier?.data,
    error: current?.error,
    /** Nothing to show yet. */
    loading: !current && !earlier,
    /** `data` is the kept answer and the fresh one is on its way. */
    refreshing: !current && !!earlier,
    /** When the kept answer on screen was read. */
    at: current ? undefined : earlier?.at,
    earlier, reload, set,
  }
}
