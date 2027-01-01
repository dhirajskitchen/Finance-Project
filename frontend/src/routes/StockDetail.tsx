import { Eye, EyeOff, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useExplain, useModel, usePortfolios, useQuote, useSentiment, useSignal, useStock, useToggleWatch, useWatchlist } from '@/api/hooks'
import type { Instrument, Portfolio } from '@/api/types'
import { useCan } from '@/auth/store'
import { HBars } from '@/components/charts/common'
import PriceChart from '@/components/charts/PriceChart'
import ShapBars from '@/components/charts/ShapBars'
import { AddHoldingDialog } from '@/components/forms/dialogs'
import { Delta, SentimentChip, SignalBadge } from '@/components/signal'
import { EmptyState, Loading, QueryView } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Segmented, Term } from '@/components/ui/misc'
import { ago, day, money, pct, signedPct } from '@/lib/format'

const NO_SIGNAL = (
  <EmptyState title="Signal not computed for this ticker yet">It will appear after the next update, once there are about 200 days of prices.</EmptyState>
)

function AddToPortfolio({ stock }: { stock: Instrument }) {
  const portfolios = usePortfolios()
  const [picking, setPicking] = useState(false)
  const [chosen, setChosen] = useState<Portfolio | null>(null)
  const fits = portfolios.data?.filter((p) => p.base_currency === stock.currency) ?? []
  return (
    <>
      <Button onClick={() => (fits.length === 1 ? setChosen(fits[0]) : setPicking(true))} disabled={!portfolios.data}>
        <Plus /> Portfolio
      </Button>
      <Dialog open={picking} onOpenChange={setPicking} title={`Add ${stock.symbol} to a portfolio`} description={`It has to be a ${stock.currency} portfolio.`}>
        <div className="grid gap-2">
          {fits.map((p) => (
            <Button
              key={p.id}
              onClick={() => {
                setPicking(false)
                setChosen(p)
              }}
            >
              {p.name}
            </Button>
          ))}
          {fits.length === 0 && (
            <p className="text-sm">
              You don't have one yet.{' '}
              <Link to="/portfolios" className="text-accent underline">
                Create a portfolio
              </Link>
            </p>
          )}
        </div>
      </Dialog>
      {chosen && (
        <AddHoldingDialog open onOpenChange={() => setChosen(null)} portfolioId={chosen.id} currency={chosen.base_currency} ticker={stock.symbol} />
      )}
    </>
  )
}

function Header({ stock }: { stock: Instrument }) {
  const quote = useQuote(stock.symbol).data
  const can = useCan('portfolio:write')
  const watchlist = useWatchlist()
  const toggle = useToggleWatch()
  const watched = watchlist.data?.some((w) => w.ticker === stock.symbol) ?? false
  const change = quote?.previous_close ? quote.price / quote.previous_close - 1 : null
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">
          {stock.symbol} <span className="text-muted font-normal">{stock.name}</span>
        </h1>
        <p className="text-muted text-sm">
          {stock.exchange} · {stock.sector}
        </p>
        {quote && (
          <p className="mt-1">
            <span className="text-2xl font-semibold tracking-tight">{money(quote.price, stock.currency, 2)}</span>{' '}
            <Delta value={change}>{signedPct(change)}</Delta>{' '}
            <span className="text-muted text-sm">{quote.source === 'delayed' ? 'Delayed quote' : 'Last close'}</span>
          </p>
        )}
      </div>
      {can && (
        <div className="flex gap-2">
          <Button
            aria-pressed={watched}
            disabled={!watchlist.data}
            onClick={() => toggle.mutate({ item: stock, on: !watched })}
          >
            {watched ? <EyeOff /> : <Eye />} {watched ? 'Unwatch' : 'Watch'}
          </Button>
          <AddToPortfolio stock={stock} />
        </div>
      )}
    </div>
  )
}

const CLASSES = [
  ['up', 'Rise', 'var(--up)'],
  ['flat', 'Little change', 'var(--flat)'],
  ['down', 'Fall', 'var(--down)'],
] as const

function SignalCard({ ticker }: { ticker: string }) {
  const signal = useSignal(ticker)
  const thresholds = useModel().data?.thresholds
  return (
    <Card>
      <CardHeader title="Signal" />
      <QueryView query={signal} missing={NO_SIGNAL}>
        {(s) => (
          <>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <SignalBadge action={s.action} large />
              <span className="text-muted text-sm">
                for the next {s.horizon_days} trading days, as of {day(s.date)}
              </span>
            </div>
            <h3 className="mt-4 mb-2 text-sm font-medium">
              <Term k="probability">Estimated chances</Term>
            </h3>
            <ul className="grid gap-2 text-sm">
              {CLASSES.map(([k, label, color]) => (
                <li key={k} className="grid grid-cols-[6.5rem_1fr_2.5rem] items-center gap-2">
                  <span>{label}</span>
                  <span className="bg-sunken h-2.5 rounded-r" aria-hidden>
                    <span className="block h-full rounded-r" style={{ width: pct(s.probabilities[k]), background: color }} />
                  </span>
                  <span className="text-right tabular-nums">{pct(s.probabilities[k], 0)}</span>
                </li>
              ))}
            </ul>
            <p className="text-muted mt-4 text-sm">
              {thresholds &&
                `Shown as Buy when a rise reaches ${pct(thresholds.buy, 0)}, or Sell when a fall reaches ${pct(thresholds.sell, 0)}. Those are this model's strongest views, and still close to a coin toss. `}
              Educational tool, not financial advice. Model {s.model_version}.
            </p>
          </>
        )}
      </QueryView>
    </Card>
  )
}

function WhyCard({ ticker }: { ticker: string }) {
  const [view, setView] = useState<'local' | 'global'>('local')
  const explain = useExplain(ticker)
  const model = useModel()
  return (
    <Card>
      <CardHeader title="Why this signal" hint={view === 'local' ? 'What mattered most in this call (SHAP values)' : 'What matters most across all stocks'}>
        <Segmented
          label="Explanation scope"
          value={view}
          onChange={setView}
          options={[
            ['local', 'This call'],
            ['global', 'Overall'],
          ]}
        />
      </CardHeader>
      {view === 'local' ? (
        <QueryView query={explain} missing={NO_SIGNAL}>
          {(e) => <ShapBars items={e.contributions} action={e.prediction} />}
        </QueryView>
      ) : (
        <QueryView query={model}>
          {(m) => (
            <HBars
              bars={m.metrics.global_importance.slice(0, 8).map((g) => ({ key: g.feature, label: g.label, value: g.importance, text: g.importance.toFixed(3) }))}
            />
          )}
        </QueryView>
      )}
    </Card>
  )
}

function RealityCheck() {
  const model = useModel()
  return (
    <Card>
      <CardHeader title="Model reality check" hint="How it did on a year of data it had never seen" />
      <QueryView query={model}>
        {({ metrics: m, baselines }) => {
          const base = baselines.majority_class.holdout
          const row = 'border-line border-b last:border-0 [&>*]:py-2'
          return (
            <>
              <table className="w-full text-sm">
                <thead>
                  <tr className={row}>
                    <th className="text-left font-medium">Measure</th>
                    <th className="text-right font-medium">Model</th>
                    <th className="text-right font-medium">Simple guess</th>
                  </tr>
                </thead>
                <tbody className="tabular-nums">
                  <tr className={row}>
                    <td>Got the direction right (guess: always up)</td>
                    <td className="text-right">{pct(m.direction.directional_accuracy)}</td>
                    <td className="text-right">{pct(m.direction.always_up_accuracy)}</td>
                  </tr>
                  <tr className={row}>
                    <td>Picked the right outcome of three (guess: most common)</td>
                    <td className="text-right">{pct(m.holdout.accuracy)}</td>
                    <td className="text-right">{pct(base.accuracy)}</td>
                  </tr>
                  <tr className={row}>
                    <td>
                      <Term k="logloss">Log-loss</Term>
                    </td>
                    <td className="text-right">{m.holdout.log_loss?.toFixed(4)}</td>
                    <td className="text-right">{base.log_loss?.toFixed(4)}</td>
                  </tr>
                </tbody>
              </table>
              <p className="bg-sunken mt-3 rounded-lg px-3 py-2 text-sm">
                {m.direction.reliable
                  ? 'The model called direction better than always guessing up, by more than chance would explain. The edge is small.'
                  : 'Not reliably better than chance at calling direction. Treat signals as one input, not an answer.'}{' '}
                <Link to="/model-card" className="underline">
                  Full model card
                </Link>
              </p>
            </>
          )
        }}
      </QueryView>
    </Card>
  )
}

function Headlines({ ticker }: { ticker: string }) {
  const sentiment = useSentiment(ticker, '1y')
  return (
    <Card>
      <CardHeader title="Recent headlines" hint="Tone scored by FinBERT, from −1 to +1" />
      <QueryView query={sentiment}>
        {({ headlines }) =>
          headlines.length === 0 ? (
            <EmptyState title="No headlines yet">The free news source covers US companies only, and is checked every 45 minutes.</EmptyState>
          ) : (
            <ul>
              {headlines.map((h) => (
                <li key={h.url ?? h.title} className="border-line flex flex-wrap items-start justify-between gap-x-4 gap-y-1 border-b py-2.5 last:border-0 sm:flex-nowrap">
                  <div className="min-w-0">
                    {h.url ? (
                      <a href={h.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                        {h.title}
                        <span className="sr-only"> (opens in a new tab)</span>
                      </a>
                    ) : (
                      h.title
                    )}
                    <p className="text-muted text-sm">
                      {h.source}, {ago(h.published_at)}
                    </p>
                  </div>
                  <SentimentChip label={h.label} score={h.score} />
                </li>
              ))}
            </ul>
          )
        }
      </QueryView>
    </Card>
  )
}

export default function StockDetail() {
  const ticker = (useParams().ticker ?? '').toUpperCase()
  const stock = useStock(ticker)
  return (
    <QueryView
      query={stock}
      loading={<Loading className="h-[36rem]" />}
      missing={
        <EmptyState title={`We don't track ${ticker} yet`}>
          Add it to a portfolio or your watchlist and its history will be loaded. Search covers US stocks and Indian stocks on NSE and BSE.
        </EmptyState>
      }
    >
      {(s) => (
        <div className="grid gap-4" key={ticker}>
          <Header stock={s} />
          <PriceChart ticker={ticker} currency={s.currency} />
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <div className="grid gap-4">
              <SignalCard ticker={ticker} />
              <RealityCheck />
            </div>
            <WhyCard ticker={ticker} />
          </div>
          <Headlines ticker={ticker} />
        </div>
      )}
    </QueryView>
  )
}
