import { keptTime } from '../../lib/keep'
import './smooth.css'

/** Says the figures on screen were read at `at` and the new ones are on their way (lib/useKept.ts). */
export default function Refreshing({ at }: { at?: number }) {
  return <span className="pc-refreshing" role="status">
    <span>正在更新</span><small>Refreshing{at ? ` · ${keptTime(at)} 的数字` : ''}</small>
  </span>
}
