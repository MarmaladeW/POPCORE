import { Component, type ErrorInfo, type ReactNode } from 'react'
import { NoAccess } from '../pages/Unauthorized'

interface Props {
  children: ReactNode
  /** Clears the error when it changes, so one page's error doesn't follow you to the next page. */
  resetKey?: string
}

interface State {
  error: Error | null
}

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[ErrorBoundary]', error, info.componentStack)
  }

  componentDidUpdate(prevProps: Props) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    if (this.state.error) {
      // A full reload for 回首页 too: whatever broke the page should not follow the person home.
      return <NoAccess zh="这一页出错了" en="Something went wrong on this page"
        why="重新加载通常就好；还不行请告诉管理员。" whyEn="Reloading usually fixes it. If not, tell an admin.">
        <button type="button" className="pc-btn pc-btn-ink" onClick={() => window.location.reload()}>重新加载 Reload</button>
        <a className="pc-btn" href="/">回首页 Home</a>
      </NoAccess>
    }
    return this.props.children
  }
}
