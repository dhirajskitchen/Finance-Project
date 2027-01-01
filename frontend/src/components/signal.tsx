import { ArrowDown, ArrowDownRight, ArrowRight, ArrowUp, ArrowUpRight, Minus } from 'lucide-react'
import type { Action, MarketRow } from '@/api/types'
import { signed, signedPct } from '@/lib/format'
import { cn } from '@/lib/utils'

const ACTION = {
  buy: { text: 'Buy', Icon: ArrowUp, cls: 'bg-up/15 text-up-ink' },
  hold: { text: 'Hold', Icon: Minus, cls: 'bg-sunken text-ink' },
  sell: { text: 'Sell', Icon: ArrowDown, cls: 'bg-down/15 text-down-ink' },
} as const

export function SignalBadge({ action, large }: { action: Action; large?: boolean }) {
  const { text, Icon, cls } = ACTION[action]
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full font-semibold',
        large ? 'px-3.5 py-1 text-lg' : 'px-2.5 py-0.5 text-sm',
        cls,
      )}
    >
      <Icon className={large ? 'size-5' : 'size-3.5'} aria-hidden /> {text}
    </span>
  )
}

export const Delta = ({ value, children }: { value: number | null; children?: React.ReactNode }) => (
  <span className={cn('tabular-nums', value && (value > 0 ? 'text-up-ink' : 'text-down-ink'))}>
    {children ?? signedPct(value)}
  </span>
)

export function SentimentArrow({ sentiment }: { sentiment: MarketRow['sentiment'] }) {
  if (!sentiment) return <span className="text-muted">No news</span>
  const { score, n_headlines: n } = sentiment
  const [Icon, text, cls] =
    score > 0.1
      ? [ArrowUpRight, 'Positive', 'text-up-ink']
      : score < -0.1
        ? [ArrowDownRight, 'Negative', 'text-down-ink']
        : [ArrowRight, 'Neutral', 'text-muted']
  return (
    <span className={cn('inline-flex items-center gap-1', cls)} title={`${signed(score)} across ${n} headlines this week`}>
      <Icon className="size-4" aria-hidden /> {text}
    </span>
  )
}

export const SentimentChip = ({ label, score }: { label: string | null; score: number | null }) => {
  if (!label || score === null) return <span className="text-muted text-sm whitespace-nowrap">Not scored yet</span>
  const cls =
    label === 'positive' ? 'bg-up/15 text-up-ink' : label === 'negative' ? 'bg-down/15 text-down-ink' : 'bg-sunken text-ink'
  return (
    <span className={cn('rounded-full px-2.5 py-0.5 text-sm whitespace-nowrap', cls)}>
      {label[0].toUpperCase() + label.slice(1)} {signed(score)}
    </span>
  )
}
