import { describe, expect, it } from 'vitest'
import type { PriceBar } from '@/api/types'
import { ago, day, duration, money, signedMoney, signedPct } from '@/lib/format'
import { bollinger, buildRows, sma } from '@/lib/indicators'
import { niceTicks } from '@/lib/utils'

describe('format', () => {
  it('uses the grouping of the currency', () => {
    expect(money(1234567, 'USD')).toBe('$1,234,567')
    expect(money(1234567, 'INR')).toBe('₹12,34,567')
    expect(money(null)).toBe('–')
  })
  it('always signs changes, except zero', () => {
    expect(signedPct(0.0123)).toBe('+1.23%')
    expect(signedPct(-0.0123)).toBe('−1.23%')
    expect(signedPct(-0.00001)).toBe('0.00%')
    expect(signedMoney(-5)).toBe('−$5.00')
  })
  it('does not shift plain dates between time zones', () => expect(day('2026-03-01')).toBe('1 Mar 2026'))
  it('words times', () => {
    expect(ago('2026-01-01T00:00:00Z', Date.parse('2026-01-01T05:00:00Z'))).toBe('5 h ago')
    expect(duration(30)).toBe('30 seconds')
    expect(duration(7200)).toBe('2 hours')
  })
})

describe('indicators', () => {
  it('averages only full windows', () => expect(sma([1, 2, 3, 4], 3)).toEqual([null, null, 2, 3]))
  it('computes Bollinger bands with the sample deviation', () => {
    expect(bollinger([1, 2, 3], 3, 2)).toEqual([null, null, [0, 4]])
  })
  const bar = (date: string, close: number): PriceBar => ({ date, open: close, high: close, low: close, close, volume: 1 })
  it('moves holiday news to the next trading day, weighted by headlines', () => {
    const news = (date: string, mean_score: number, n_headlines: number) => ({ date, mean_score, n_headlines, pos_share: 0, neg_share: 0 })
    const rows = buildRows([bar('2026-01-02', 1), bar('2026-01-05', 2)], '2026-01-01', [news('2026-01-03', 1, 3), news('2026-01-05', -1, 1)], [])
    expect(rows[0].sentiment).toBeNull()
    expect(rows[1]).toMatchObject({ sentiment: 0.5, headlines: 4 })
  })
  it('starts the projection at the last close', () => {
    const f = { date: '2026-01-05', ets: 12, naive: 10, lower80: 9, upper80: 13, lower95: 8, upper95: 14 }
    const rows = buildRows([bar('2026-01-02', 10)], '2026-01-01', [], [f])
    expect(rows.map((r) => r.projection)).toEqual([10, 12])
    expect(rows[1].close).toBeUndefined()
  })
})

it('picks round axis values inside the range', () => {
  expect(niceTicks(-1290, 1730)).toEqual([-1000, 0, 1000])
  expect(niceTicks(0, 10)).toEqual([0, 2, 4, 6, 8, 10])
  expect(niceTicks(5, 5)).toEqual([5])
})
