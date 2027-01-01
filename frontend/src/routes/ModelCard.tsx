import { Link } from 'react-router-dom'
import { useModel } from '@/api/hooks'
import type { ModelCard as Data } from '@/api/types'
import { useAuth } from '@/auth/store'
import { HBars } from '@/components/charts/common'
import { ThemeToggle } from '@/components/layout/AppShell'
import { Loading, QueryView } from '@/components/states'
import { Card, CardHeader } from '@/components/ui/card'
import { Term } from '@/components/ui/misc'
import { day, pct } from '@/lib/format'

const BASELINES: Record<string, string> = {
  majority_class: 'Always the most common outcome',
  persistence: 'Repeat of the last few days',
  logistic_regression: 'Logistic regression',
}

function Body({ m }: { m: Data }) {
  const { metrics: x, baselines } = m
  const s = x.sentiment_experiment
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader title="What it does" />
        <div className="grid max-w-prose gap-3">
          <p>
            For each stock, the model estimates the chance that the price rises, falls or barely moves over the next {m.horizon_days} trading days.
            "Barely moves" adapts to how jumpy each stock normally is.
          </p>
          <p>
            A stock is shown as Buy when the estimated chance of a rise is at least {pct(m.thresholds.buy, 0)}, as Sell when the chance of a fall is at
            least {pct(m.thresholds.sell, 0)}, and as Hold otherwise.
          </p>
          <p>
            It was trained on {x.data.rows.toLocaleString('en-US')} daily records of {x.data.tickers} large US and Indian companies from{' '}
            {day(x.data.start)} to {day(x.data.end)}. It looks at {m.features.length} measures of price, trend, volatility and volume.
          </p>
        </div>
      </Card>
      <Card>
        <CardHeader title="How well it works" hint={`Tested on data from ${day(x.data.holdout_start)} onwards, which wasn't used to build it`} />
        <div className="overflow-x-auto">
          <table className="w-full text-sm tabular-nums">
            <thead>
              <tr className="border-line [&>th]:text-muted border-b [&>th]:py-2 [&>th]:pr-4 [&>th]:text-left [&>th]:font-medium">
                <th scope="col">Method</th>
                <th scope="col">Right outcome of three</th>
                <th scope="col">
                  <Term k="logloss">Log-loss</Term>
                </th>
              </tr>
            </thead>
            <tbody className="[&>tr>*]:py-2 [&>tr>*]:pr-4">
              <tr className="border-line border-b font-semibold">
                <th scope="row" className="text-left">
                  This model
                </th>
                <td>{pct(x.holdout.accuracy)}</td>
                <td>{x.holdout.log_loss?.toFixed(4)}</td>
              </tr>
              {Object.entries(baselines).map(([k, b]) => (
                <tr key={k} className="border-line border-b last:border-0">
                  <th scope="row" className="text-left font-normal">
                    {BASELINES[k] ?? k}
                  </th>
                  <td>{pct(b.holdout.accuracy)}</td>
                  <td>{b.holdout.log_loss?.toFixed(4) ?? '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 grid max-w-prose gap-3">
          <p>
            Asked only whether a stock would go up or down, it was right {pct(x.direction.directional_accuracy)} of the time. Always answering "up" was
            right {pct(x.direction.always_up_accuracy)} of the time.{' '}
            <strong>
              {x.direction.reliable
                ? 'That difference is larger than chance alone would explain, but small.'
                : 'That difference is too small to tell apart from luck.'}
            </strong>
          </p>
          <p>
            Its stated chances are honest: they differ from what happened by {(x.ece * 100).toFixed(1)} percentage points on average (<Term k="calibration">calibration error</Term>).
          </p>
        </div>
      </Card>
      <Card>
        <CardHeader title="What it pays attention to" hint="Average influence of each measure on its estimates (mean absolute SHAP value)" />
        <HBars bars={x.global_importance.slice(0, 10).map((g) => ({ key: g.feature, label: g.label, value: g.importance, text: g.importance.toFixed(3) }))} />
      </Card>
      <Card>
        <CardHeader title="Does news help?" />
        <p className="max-w-prose">
          {s.log_loss
            ? `We trained it with and without news tone and compared them on ${s.test_rows?.toLocaleString('en-US')} records. ${
                s.use ? 'News improved the estimates slightly, so the live model uses it.' : "News didn't improve the estimates in a meaningful way, so the live model leaves it out."
              } News tone is still shown next to prices for context.`
            : "There isn't enough news history yet to test this fairly, so the live model uses prices and volume only. News tone is shown next to prices for context. The test runs again at each retraining."}
        </p>
      </Card>
      <Card>
        <CardHeader title="Where it fails" />
        <ul className="grid max-w-prose list-disc gap-2 pl-5">
          <li>It knows nothing about earnings dates, company results, interest rates or events that haven't shown up in prices.</li>
          <li>It was trained on companies that are large today. Companies that shrank or failed are missing, which flatters the results.</li>
          <li>Its history covers about seven years, mostly rising markets. It may do worse in conditions it hasn't seen.</li>
          <li>It ignores trading costs and taxes, which would outweigh an edge this small.</li>
          <li>Stocks outside the training list get signals too, and those haven't been tested.</li>
          <li>It rarely says Sell with conviction, so Hold doesn't mean a stock is safe.</li>
        </ul>
      </Card>
      <p className="text-muted text-sm">
        Version {m.version}, trained on {day(m.trained_at)}. Educational tool, not financial advice.
      </p>
    </div>
  )
}

export default function ModelCard() {
  const model = useModel()
  const signedIn = useAuth((s) => s.status === 'in')
  return (
    <div className="mx-auto max-w-3xl px-4 py-5">
      <div className="mb-4 flex items-center justify-between">
        <Link to={signedIn ? '/' : '/login'} className="text-accent text-sm underline">
          {signedIn ? 'Back to the app' : 'Sign in'}
        </Link>
        <ThemeToggle />
      </div>
      <main>
        <h1 className="mb-4 text-2xl font-semibold tracking-tight">About the signal model</h1>
        <QueryView query={model} loading={<Loading className="h-96" />}>
          {(m) => <Body m={m} />}
        </QueryView>
      </main>
    </div>
  )
}
