import { useState } from 'react'
import { useRisk } from '@/api/hooks'
import type { Currency, RiskReport, VarMethod } from '@/api/types'
import { KpiCard } from '@/components/cards/KpiCard'
import { ChartCard, HBars } from '@/components/charts/common'
import { CorrelationHeatmap, VarHistogram } from '@/components/charts/portfolio'
import { EmptyState, Loading, QueryView } from '@/components/states'
import { Card, CardHeader } from '@/components/ui/card'
import { Segmented, Term } from '@/components/ui/misc'
import { day, money, pct, signed } from '@/lib/format'

const METHODS: [VarMethod, string][] = [
  ['historical', 'Historical'],
  ['parametric', 'Parametric'],
  ['monte_carlo', 'Monte Carlo'],
]
const EXPLAIN: Record<VarMethod, string> = {
  historical: "Replays the past year's actual daily moves on today's holdings.",
  parametric: 'Assumes daily moves follow a bell curve. Real markets have more extreme days than that.',
  monte_carlo: 'Simulates 10,000 days in which your holdings move together as they did in the past year.',
}

function Report({ r, currency, method, setMethod }: { r: RiskReport; currency: Currency; method: VarMethod; setMethod: (m: VarMethod) => void }) {
  const v = r.var[method]
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted text-sm">
          Based on {r.n_observations} trading days up to {day(r.as_of)}.
        </p>
        <Segmented label="VaR method" value={method} onChange={setMethod} options={METHODS} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <KpiCard label={<Term k="var">1-day VaR (95%)</Term>} value={money(v['95'].amount, currency, 0)} note={pct(v['95'].pct, 2)} />
        <KpiCard label={<Term k="var99">1-day VaR (99%)</Term>} value={money(v['99'].amount, currency, 0)} note={pct(v['99'].pct, 2)} />
        <KpiCard label={<Term k="volatility">Yearly volatility</Term>} value={pct(r.volatility_annual)} />
        <KpiCard label={<Term k="diversification">Diversification ratio</Term>} value={r.diversification_ratio.toFixed(2)} />
        <KpiCard
          label={<Term k="hhi">Concentration (HHI)</Term>}
          value={r.concentration.hhi.toFixed(2)}
          note={`Top 3: ${pct(r.concentration.top3_share, 0)}`}
        />
      </div>
      <ChartCard
        title="One-day gains and losses"
        hint={EXPLAIN[method]}
        table={{
          columns: ['From', 'To', 'Days'],
          rows: r.histogram.map((b) => [money(b.from, currency), money(b.to, currency), b.count]),
        }}
      >
        <VarHistogram risk={r} method={method} currency={currency} />
        <p className="text-muted mt-2 text-sm">
          Orange bars are losses beyond the 95% VaR. On those days the average loss is {money(v['95'].es_amount, currency, 0)} (
          <Term k="es">expected shortfall</Term>). Bars show {r.histogram_source}.
        </p>
      </ChartCard>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title={<Term k="riskShare">Where the risk comes from</Term>} hint="Share of the portfolio's day-to-day movement" />
          <HBars
            bars={r.contributions.map((c) => ({
              key: c.ticker,
              label: <strong className="font-semibold">{c.ticker}</strong>,
              value: c.risk_share,
              text: pct(c.risk_share),
              detail: `${pct(c.weight)} of the value; ${money(c.component_var_95, currency, 0)} of the parametric 95% VaR`,
            }))}
          />
        </Card>
        <Card>
          <CardHeader title="Sector exposure" hint="Share of the portfolio's value" />
          <HBars bars={r.sector_exposure.map((s) => ({ key: s.sector, label: s.sector, value: s.share, text: pct(s.share) }))} />
        </Card>
      </div>
      {r.correlation && (
        <Card>
          <CardHeader
            title={<Term k="correlation">How holdings move together</Term>}
            hint={`Correlation of daily returns. Average: ${signed(r.correlation.average)}. Blue moves together, orange in opposite directions.`}
          />
          <CorrelationHeatmap tickers={r.correlation.tickers} matrix={r.correlation.matrix} />
        </Card>
      )}
    </div>
  )
}

export default function RiskTab({ id, currency }: { id: number; currency: Currency }) {
  const [method, setMethod] = useState<VarMethod>('historical')
  const risk = useRisk(id, method)
  const empty = (
    <Card>
      <EmptyState title="Not enough price history yet">Risk figures need at least 60 trading days of prices for a holding.</EmptyState>
    </Card>
  )
  return (
    <QueryView query={risk} loading={<Loading className="h-[32rem]" />} missing={empty}>
      {(r) => {
        const notes = [
          r.insufficient_history.length > 0 && `Insufficient history, left out of risk: ${r.insufficient_history.join(', ')}.`,
          r.missing_prices.length > 0 && `No prices yet: ${r.missing_prices.join(', ')}.`,
          r.stale_prices.length > 0 && `Prices lag the other holdings: ${r.stale_prices.join(', ')}.`,
        ].filter(Boolean)
        return (
          <>
            {notes.length > 0 && <p className="bg-warn-bg text-warn-ink mb-4 rounded-lg px-3 py-2 text-sm">{notes.join(' ')}</p>}
            {/* r.method, not the toggle: while a new method loads, labels must match the figures shown */}
            {r.available ? <Report r={r} currency={currency} method={risk.isPlaceholderData ? r.method : method} setMethod={setMethod} /> : empty}
          </>
        )
      }}
    </QueryView>
  )
}
