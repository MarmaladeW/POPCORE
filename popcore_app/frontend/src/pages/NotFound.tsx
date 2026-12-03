import { NoAccess } from './Unauthorized'

// An address with no page behind it. The same plain look as a closed page: what happened, and one way out.
export default function NotFound() {
  return <NoAccess zh="没有这一页" en="This page does not exist"
    why="地址可能打错了，或者这一页已经搬走。" whyEn="The address may be mistyped, or the page has moved." />
}
