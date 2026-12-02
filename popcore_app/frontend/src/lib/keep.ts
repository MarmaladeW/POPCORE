// The last answer a screen got, kept in memory while the tab stays open (owner, 2026-12-02: "not as smooth as i wish").
// Coming back to a screen shows that answer at once while the fresh one loads. Nothing is written to the device, a
// full reload starts empty, and the app empties it when the signed-in person changes.
export interface Kept<T> { data: T; at: number }

const LIMIT = 24
const kept = new Map<string, Kept<unknown>>()

export function keepRead<T>(key: string): Kept<T> | undefined {
  return kept.get(key) as Kept<T> | undefined
}

/** Keeps `data` as the newest answer for `key`; the answers asked for longest ago are let go beyond LIMIT. */
export function keepWrite<T>(key: string, data: T, at = Date.now()) {
  kept.delete(key)
  kept.set(key, { data, at })
  while (kept.size > LIMIT) kept.delete(kept.keys().next().value as string)
}

/** Lets go of every answer whose key starts with `prefix` (all of them without one). */
export function keepDrop(prefix = '') {
  for (const key of [...kept.keys()]) if (key.startsWith(prefix)) kept.delete(key)
}

/** "15:42": when the answer on screen was read, for the 正在更新 mark. */
export function keptTime(at: number) {
  const when = new Date(at)
  return `${String(when.getHours()).padStart(2, '0')}:${String(when.getMinutes()).padStart(2, '0')}`
}
