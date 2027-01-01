import type { Action, Contribution } from '@/api/types'
import { featureValue, signed } from '@/lib/format'

/** Diverging bars around a centre line: right supports the call, left works against it. Direction is also
 * written out, so neither colour nor position is needed to read it. */
export default function ShapBars({ items, action }: { items: Contribution[]; action: Action }) {
  const max = Math.max(...items.map((c) => Math.abs(c.shap)), 1e-9)
  const call = { buy: 'Buy', hold: 'Hold', sell: 'Sell' }[action]
  return (
    <div>
      <div className="text-muted mb-2 flex justify-between text-sm" aria-hidden>
        <span>← Against {call}</span>
        <span>Supports {call} →</span>
      </div>
      <ul className="grid gap-3.5">
        {items.map((c) => {
          const pro = c.shap >= 0
          const width = `${(Math.abs(c.shap) / max) * 50}%`
          return (
            <li key={c.feature} className="text-sm">
              <div className="flex justify-between gap-3">
                <span>
                  {c.label} <span className="text-muted tabular-nums">{featureValue(c)}</span>
                </span>
                <span className="tabular-nums" title="Contribution in log-odds">
                  {signed(c.shap, 3)}
                </span>
              </div>
              <div className="bg-sunken relative my-1 h-2.5 rounded" aria-hidden>
                <div
                  className={`absolute inset-y-0 ${pro ? 'left-1/2 rounded-r' : 'right-1/2 rounded-l'}`}
                  style={{ width, background: pro ? 'var(--up)' : 'var(--down)' }}
                />
                <div className="bg-muted absolute inset-y-[-3px] left-1/2 w-px" />
              </div>
              <p className="text-muted">
                {c.caption}, which {pro ? 'supports' : 'works against'} {call}
                {action === 'hold' && ` and leans the model toward ${c.lean === 'buy' ? 'Buy' : 'Sell'}`}.
              </p>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
