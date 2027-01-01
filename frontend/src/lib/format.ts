import type { Contribution } from '@/api/types'

const locale = (currency: string) => (currency === 'INR' ? 'en-IN' : 'en-US')

export function money(v: number | null | undefined, currency = 'USD', digits?: number): string {
  if (v == null) return '–'
  const d = digits ?? (Math.abs(v) < 1000 ? 2 : 0)
  return new Intl.NumberFormat(locale(currency), {
    style: 'currency',
    currency,
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  }).format(v)
}

export const moneyCompact = (v: number, currency = 'USD') =>
  new Intl.NumberFormat(locale(currency), {
    style: 'currency',
    currency,
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(v)

export const pct = (v: number | null | undefined, digits = 1) =>
  v == null ? '–' : `${(v * 100).toFixed(digits)}%`

/** Always carries a sign, so direction never depends on colour. Uses a real minus sign. */
export function signedPct(v: number | null | undefined, digits = 2): string {
  if (v == null) return '–'
  const s = (Math.abs(v) * 100).toFixed(digits)
  return `${Number(s) === 0 ? '' : v > 0 ? '+' : '−'}${s}%`
}

export function signedMoney(v: number | null | undefined, currency = 'USD'): string {
  if (v == null) return '–'
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${money(Math.abs(v), currency)}`
}

export const signed = (v: number, digits = 2) =>
  `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(digits)}`

/** A plain date (no time) must not shift with the viewer's time zone. */
export const day = (iso: string | null | undefined, withYear = true) =>
  iso
    ? new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString('en-GB', {
        day: 'numeric',
        month: 'short',
        ...(withYear ? { year: 'numeric' } : {}),
        timeZone: 'UTC',
      })
    : '–'

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export function ago(iso: string, now = Date.now()): string {
  const min = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000))
  if (min < 60) return `${min} min ago`
  if (min < 48 * 60) return `${Math.round(min / 60)} h ago`
  return `${Math.round(min / 1440)} days ago`
}

export function duration(seconds: number): string {
  if (seconds < 90) return `${seconds} seconds`
  if (seconds < 5400) return `${Math.round(seconds / 60)} minutes`
  return `${Math.round(seconds / 3600)} hours`
}

export function featureValue(c: Pick<Contribution, 'value' | 'format'>): string {
  if (c.value == null) return 'n/a'
  if (c.format === 'percent') return signedPct(c.value, 1)
  if (c.format === 'ratio') return `${c.value.toFixed(1)}×`
  return Math.abs(c.value) >= 10 ? c.value.toFixed(0) : c.value.toFixed(2)
}
