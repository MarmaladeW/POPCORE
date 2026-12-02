import './smooth.css'

/** Fills the page while a section's page file loads; the shell (top bar, navigation) stays where it is. */
export default function PagePlaceholder() {
  return <div className="pc-page-wait" role="status" aria-live="polite">
    <span className="pc-sr">正在打开 Loading page…</span>
    <i aria-hidden="true" />
    <div className="pc-page-wait-panel" aria-hidden="true">
      {[0, 1, 2, 3, 4].map(row => <div key={row}><i /><i /></div>)}
    </div>
  </div>
}
