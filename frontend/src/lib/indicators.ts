import type { ForecastPoint, PriceBar, SentimentDay } from '@/api/types'

/** Simple moving average; null until the window is full. */
export function sma(values: number[], n: number): (number | null)[] {
  let sum = 0
  return values.map((v, i) => {
    sum += v - (i >= n ? values[i - n] : 0)
    return i >= n - 1 ? sum / n : null
  })
}

/** Bollinger bands: the n-day average plus and minus k sample standard deviations. */
export function bollinger(values: number[], n = 20, k = 2): ([number, number] | null)[] {
  return sma(values, n).map((mean, i) => {
    if (mean === null) return null
    const w = values.slice(i - n + 1, i + 1)
    const sd = Math.sqrt(w.reduce((s, v) => s + (v - mean) ** 2, 0) / (n - 1))
    return [mean - k * sd, mean + k * sd]
  })
}

export interface ChartRow {
  date: string
  open?: number
  high?: number
  low?: number
  close?: number
  volume?: number | null
  wick?: [number, number]
  ma20?: number | null
  ma50?: number | null
  bands?: [number, number] | null
  sentiment?: number | null
  headlines?: number
  projection?: number
  naive?: number
  band80?: [number, number]
  band95?: [number, number]
}

/**
 * One row per trading day for the price and sentiment charts, so both share the same x-axis.
 * Indicators are computed on everything loaded and trimmed afterwards: that way the first visible day already
 * has its averages. News dated on a holiday moves to the next day that has a price.
 */
export function buildRows(prices: PriceBar[], from: string, sentiment: SentimentDay[], forecast: ForecastPoint[]): ChartRow[] {
  const closes = prices.map((p) => p.close)
  const [ma20, ma50, bands] = [sma(closes, 20), sma(closes, 50), bollinger(closes)]
  const rows: ChartRow[] = prices
    .map((p, i) => ({ ...p, wick: [p.low, p.high] as [number, number], ma20: ma20[i], ma50: ma50[i], bands: bands[i] }))
    .filter((p) => p.date >= from)

  const news = new Map<string, { total: number; n: number }>()
  let r = 0
  for (const s of sentiment) {
    while (r < rows.length && rows[r].date < s.date) r++
    if (r === rows.length) break
    const entry = news.get(rows[r].date) ?? { total: 0, n: 0 }
    news.set(rows[r].date, { total: entry.total + s.mean_score * s.n_headlines, n: entry.n + s.n_headlines })
  }
  for (const row of rows) {
    const e = news.get(row.date)
    row.sentiment = e ? e.total / e.n : null
    row.headlines = e?.n ?? 0
  }

  const last = rows.at(-1)
  if (last?.close !== undefined && forecast.length) {
    const c = last.close
    Object.assign(last, { projection: c, naive: c, band80: [c, c], band95: [c, c] })
    for (const f of forecast) {
      rows.push({
        date: f.date,
        projection: f.ets,
        naive: f.naive,
        band80: [f.lower80, f.upper80],
        band95: [f.lower95, f.upper95],
      })
    }
  }
  return rows
}
