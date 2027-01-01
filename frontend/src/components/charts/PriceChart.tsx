import { useMemo, useState } from 'react'
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useForecast, usePrices, useSentiment } from '@/api/hooks'
import type { Currency } from '@/api/types'
import { EmptyState, Loading, QueryView, StaleBanner } from '@/components/states'
import { Chip, Segmented, Term } from '@/components/ui/misc'
import { day, money, signed } from '@/lib/format'
import { buildRows, type ChartRow } from '@/lib/indicators'
import { AXIS, ChartCard, CURSOR, GRID, Swatch, TooltipBox } from './common'

type Range = '1m' | '3m' | '6m' | '1y'
const DAYS: Record<Range, number> = { '1m': 31, '3m': 92, '6m': 183, '1y': 366 }
const SYNC = 'price-and-sentiment'
// Equal left and right edges on both charts keep their x-axes lined up
const FRAME = { top: 8, right: 8, bottom: 0, left: 0 }
const Y_WIDTH = 56

interface CandleProps {
  x?: number
  y?: number
  width?: number
  height?: number
  payload?: ChartRow
}

/** The bar spans low to high. Hollow body = closed higher, filled = closed lower, so it reads without colour. */
function Candle({ x = 0, y = 0, width = 0, height = 0, payload }: CandleProps) {
  const { open, close, high, low } = payload ?? {}
  if (open === undefined || close === undefined || high === undefined || low === undefined) return null
  const at = (v: number) => (high === low ? y : y + ((high - v) / (high - low)) * height)
  const up = close >= open
  const color = up ? 'var(--up)' : 'var(--down)'
  const mid = x + width / 2
  const body = Math.min(Math.max(width * 0.7, 1), 12)
  const top = at(Math.max(open, close))
  return (
    <g stroke={color}>
      <line x1={mid} x2={mid} y1={y} y2={y + height} />
      <rect
        x={mid - body / 2}
        y={top}
        width={body}
        height={Math.max(at(Math.min(open, close)) - top, 1)}
        fill={up ? 'var(--surface)' : color}
      />
    </g>
  )
}

interface TipProps {
  active?: boolean
  payload?: readonly { payload: ChartRow }[]
}

const PriceTip = ({ active, payload, currency }: TipProps & { currency: Currency }) => {
  const r = payload?.[0]?.payload
  if (!active || !r) return null
  const m = (v: number | null | undefined) => money(v, currency, 2)
  if (r.close === undefined) {
    return (
      <TooltipBox
        title={`${day(r.date)} (projection)`}
        rows={[
          ['Projection', m(r.projection)],
          ['95% range', `${m(r.band95?.[0])} to ${m(r.band95?.[1])}`],
          ['If nothing changes', m(r.naive)],
        ]}
      />
    )
  }
  return (
    <TooltipBox
      title={day(r.date)}
      rows={[
        ['Close', m(r.close)],
        ['Open', m(r.open)],
        ['High / low', `${m(r.high)} / ${m(r.low)}`],
        ['News tone', r.sentiment == null ? 'No headlines' : `${signed(r.sentiment)} (${r.headlines})`],
      ]}
    />
  )
}

export default function PriceChart({ ticker, currency }: { ticker: string; currency: Currency }) {
  const [range, setRange] = useState<Range>('6m')
  const [style, setStyle] = useState<'line' | 'candles'>('line')
  const [show, setShow] = useState({ ma: false, bands: false, projection: false })
  // Load more than is shown, so 50-day averages exist from the first visible day
  const prices = usePrices(ticker, range === '1y' || range === '6m' ? '5y' : '1y')
  const sentiment = useSentiment(ticker, '1y')
  const forecast = useForecast(ticker, show.projection)

  const rows = useMemo(() => {
    const from = new Date(Date.now() - DAYS[range] * 86_400_000).toISOString().slice(0, 10)
    return buildRows(
      prices.data?.prices ?? [],
      from,
      sentiment.data?.daily ?? [],
      show.projection ? (forecast.data?.forecast ?? []) : [],
    )
  }, [prices.data, sentiment.data, forecast.data, range, show.projection])

  const newsDays = rows.filter((r) => r.sentiment != null).length
  const toggle = (k: keyof typeof show) => () => setShow((s) => ({ ...s, [k]: !s[k] }))

  return (
    <ChartCard
      title="Price and news tone"
      hint={prices.data?.last_updated && `Adjusted daily prices up to ${day(prices.data.last_updated)}`}
      table={{
        columns: ['Date', 'Open', 'High', 'Low', 'Close', 'News tone', 'Headlines'],
        rows: rows
          .filter((r) => r.close !== undefined)
          .reverse()
          .map((r) => [
            day(r.date),
            ...[r.open, r.high, r.low, r.close].map((v) => money(v, currency, 2)),
            r.sentiment == null ? '–' : signed(r.sentiment),
            r.headlines ?? 0,
          ]),
      }}
      controls={
        <Segmented
          label="Time range"
          value={range}
          onChange={setRange}
          options={[
            ['1m', '1M'],
            ['3m', '3M'],
            ['6m', '6M'],
            ['1y', '1Y'],
          ]}
        />
      }
    >
      <QueryView query={prices} loading={<Loading className="h-96" />}>
        {(data) =>
          data.prices.length === 0 ? (
            <EmptyState title="No prices yet">
              If this stock was just added, its history is being loaded and will appear in a minute or two.
            </EmptyState>
          ) : (
            <>
              {data.stale && <StaleBanner asOf={data.last_updated} />}
              <div className="my-3 flex flex-wrap items-center gap-2">
                <Chip aria-pressed={style === 'candles'} onClick={() => setStyle(style === 'line' ? 'candles' : 'line')}>
                  Candles
                </Chip>
                <Chip aria-pressed={show.ma} onClick={toggle('ma')}>
                  20/50-day averages
                </Chip>
                <Chip aria-pressed={show.bands} onClick={toggle('bands')}>
                  Bollinger bands
                </Chip>
                <Chip aria-pressed={show.projection} onClick={toggle('projection')}>
                  5-day projection
                </Chip>
              </div>
              <div role="img" aria-label={`Price chart for ${ticker}. Use the Table button for the numbers.`}>
                <ResponsiveContainer width="100%" height={320}>
                  <ComposedChart data={rows} margin={FRAME} syncId={SYNC}>
                    <CartesianGrid {...GRID} />
                    <XAxis dataKey="date" {...AXIS} minTickGap={48} tickFormatter={(d: string) => day(d, range === '1y')} />
                    <YAxis
                      domain={['auto', 'auto']}
                      width={Y_WIDTH}
                      {...AXIS}
                      axisLine={false}
                      tickFormatter={(v: number) => v.toLocaleString('en-US', { maximumFractionDigits: v < 20 ? 1 : 0 })}
                    />
                    <Tooltip content={<PriceTip currency={currency} />} cursor={CURSOR} isAnimationActive={false} />
                    {show.bands && <Area dataKey="bands" fill="var(--flat)" fillOpacity={0.15} stroke="none" isAnimationActive={false} />}
                    {show.projection && (
                      <>
                        <Area dataKey="band95" fill="var(--c1)" fillOpacity={0.12} stroke="none" isAnimationActive={false} />
                        <Area dataKey="band80" fill="var(--c1)" fillOpacity={0.18} stroke="none" isAnimationActive={false} />
                      </>
                    )}
                    {style === 'line' ? (
                      <Line dataKey="close" stroke="var(--c1)" strokeWidth={2} dot={false} isAnimationActive={false} />
                    ) : (
                      <Bar dataKey="wick" shape={<Candle />} isAnimationActive={false} />
                    )}
                    {show.ma && (
                      <>
                        <Line dataKey="ma20" stroke="var(--c2)" strokeWidth={2} dot={false} isAnimationActive={false} />
                        <Line dataKey="ma50" stroke="var(--c7)" strokeWidth={2} dot={false} isAnimationActive={false} />
                      </>
                    )}
                    {show.projection && (
                      <>
                        <Line dataKey="naive" stroke="var(--muted)" strokeWidth={1.5} strokeDasharray="2 4" dot={false} isAnimationActive={false} />
                        <Line dataKey="projection" stroke="var(--c1)" strokeWidth={2} strokeDasharray="6 4" dot={false} isAnimationActive={false} />
                      </>
                    )}
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
                {style === 'candles' && <span className="text-muted text-sm">Hollow: closed higher. Filled: closed lower.</span>}
                {show.ma && (
                  <>
                    <Swatch line color="var(--c2)">20-day average</Swatch>
                    <Swatch line color="var(--c7)">50-day average</Swatch>
                  </>
                )}
                {show.bands && <Swatch color="var(--flat)">Bollinger bands (20 days, 2 deviations)</Swatch>}
                {show.projection && forecast.data && (
                  <>
                    <Swatch line color="var(--c1)">Projection with 80% and 95% ranges</Swatch>
                    <Swatch line color="var(--muted)">If nothing changes</Swatch>
                  </>
                )}
              </div>
              {show.projection && (
                <div className="bg-sunken mt-3 rounded-lg px-3 py-2 text-sm">
                  <QueryView query={forecast} loading="Calculating…" missing="Not enough history for a projection.">
                    {({ evaluation: ev }) => (
                      <>
                        <strong>Statistical projection, not a prediction to trade on.</strong> Over the last{' '}
                        {ev.window_days} sessions its next-day error was {(ev.ets.mape * 100).toFixed(2)}%, against{' '}
                        {(ev.naive.mape * 100).toFixed(2)}% for simply assuming no change.{' '}
                        {ev.ets_beats_naive ? 'That is a small improvement.' : 'It did not beat that simple assumption.'}
                      </>
                    )}
                  </QueryView>
                </div>
              )}
              <h3 className="mt-5 mb-1 text-sm font-medium">
                <Term k="sentiment">Daily news tone</Term>
              </h3>
              {newsDays > 0 ? (
                <div role="img" aria-label={`Daily news sentiment for ${ticker}, on the same dates as the price chart.`}>
                  <ResponsiveContainer width="100%" height={120}>
                    <ComposedChart data={rows} margin={{ ...FRAME, bottom: 8 }} syncId={SYNC}>
                      <CartesianGrid {...GRID} />
                      <XAxis dataKey="date" hide />
                      <YAxis domain={[-1, 1]} ticks={[-1, 0, 1]} interval={0} width={Y_WIDTH} {...AXIS} axisLine={false} tickFormatter={(v: number) => signed(v, 0)} />
                      <ReferenceLine y={0} stroke="var(--axis)" />
                      {/* The synced price tooltip already shows the value */}
                      <Tooltip content={() => null} cursor={CURSOR} />
                      <Line dataKey="sentiment" stroke="var(--c7)" strokeWidth={2} dot={newsDays < 10 ? { r: 3 } : false} connectNulls isAnimationActive={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              ) : sentiment.isError ? (
                <p className="text-muted text-sm">News tone couldn't be loaded.</p>
              ) : (
                <p className="text-muted text-sm">
                  {sentiment.isPending
                    ? 'Loading…'
                    : sentiment.data.last_available
                      ? `No scored headlines in this period. The latest are from ${day(sentiment.data.last_available)}.`
                      : 'No scored headlines for this stock yet.'}
                </p>
              )}
            </>
          )
        }
      </QueryView>
    </ChartCard>
  )
}
