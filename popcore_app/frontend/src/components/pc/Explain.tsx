import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'

// Always-on explanation keeps to one line; 说明 opens the rest (owner, 2026-12-02: the site is "a bit chubby").
// The whole text stays in the page for screen readers; 说明 shows only when a line cannot hold it.
export default function Explain({ children, tone, className }: { children: ReactNode; tone?: 'notice'; className?: string }) {
  const text = useRef<HTMLSpanElement>(null)
  const [open, setOpen] = useState(false)
  const [clipped, setClipped] = useState(false)
  useLayoutEffect(() => {
    const line = text.current
    if (!line || open) return
    const measure = () => setClipped(line.scrollWidth > line.clientWidth + 1)
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(line)
    return () => watch.disconnect()
  }, [open])
  return <p className={['pc-explain', tone && `pc-explain-${tone}`, className].filter(Boolean).join(' ')} data-open={open || undefined}>
    <span ref={text}>{children}</span>
    {(clipped || open) && <button type="button" aria-expanded={open} onClick={() => setOpen(value => !value)}>{open ? '收起' : '说明'}</button>}
  </p>
}
