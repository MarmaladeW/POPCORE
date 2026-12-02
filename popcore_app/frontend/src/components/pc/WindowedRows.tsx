import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import './smooth.css'

/**
 * A long list drawn a block at a time: only the blocks near the screen are in the page, the others hold their
 * height, so 950 rows cost about as much as 60. Rows may differ in height; a block's own height is measured once it
 * has been drawn. `renderBlock` returns the rows of one block (their own <ul>, say).
 */
export default function WindowedRows<T>({ items, block = 30, rowHeight, renderBlock }: {
  items: T[]; block?: number; rowHeight: number; renderBlock: (rows: T[], index: number) => ReactNode
}) {
  const blocks = useMemo(() => {
    const out: T[][] = []
    for (let start = 0; start < items.length; start += block) out.push(items.slice(start, start + block))
    return out
  }, [items, block])
  // The first block is always drawn; its real height replaces the guess for the blocks not drawn yet.
  const first = useRef<HTMLDivElement>(null)
  const [measured, setMeasured] = useState<number>()
  const firstRows = blocks[0]?.length ?? 0
  useLayoutEffect(() => {
    const height = first.current?.offsetHeight
    if (height && firstRows) setMeasured(height / firstRows)
  }, [firstRows, items])
  const perRow = measured ?? rowHeight
  return <div className="pc-windowed">
    {/* A block whose row count changed starts over, so it never holds the height of the rows it had before. */}
    {blocks.map((rows, index) => <Block key={`${index}:${rows.length}`} holder={index === 0 ? first : undefined} always={index === 0} guess={rows.length * perRow}>
      {() => renderBlock(rows, index)}
    </Block>)}
  </div>
}

// The box that scrolls the list. In this app that is <body> (html and body both clip sideways), not the window, and
// an observer's margin only counts on the box it is given.
function scroller(element: HTMLElement): Element | null {
  for (let node = element.parentElement; node; node = node.parentElement) {
    const flow = getComputedStyle(node).overflowY
    if ((flow === 'auto' || flow === 'scroll') && node.scrollHeight > node.clientHeight && node !== document.scrollingElement) return node
  }
  return null
}

function Block({ always, guess, holder, children }: { always: boolean; guess: number; holder?: React.RefObject<HTMLDivElement>; children: () => ReactNode }) {
  const own = useRef<HTMLDivElement>(null)
  const ref = holder ?? own
  const [near, setNear] = useState(always)
  const drawnHeight = useRef<number>()
  useEffect(() => {
    const element = ref.current
    if (always || !element) return
    if (typeof IntersectionObserver === 'undefined') { setNear(true); return }
    // About one phone screen above and below counts as near, so a normal scroll never meets an empty block.
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting && element.childElementCount) drawnHeight.current = element.offsetHeight
      setNear(entry.isIntersecting)
    }, { root: scroller(element), rootMargin: '900px 0px' })
    observer.observe(element)
    return () => observer.disconnect()
  }, [always, ref])
  return <div ref={ref} style={near ? undefined : { height: drawnHeight.current ?? guess }}>{near ? children() : null}</div>
}
