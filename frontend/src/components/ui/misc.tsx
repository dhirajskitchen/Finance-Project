import { Info } from 'lucide-react'
import { Tabs as T, ToggleGroup, Tooltip } from 'radix-ui'
import type { ComponentProps, ReactNode } from 'react'
import { cn } from '@/lib/utils'

export const Skeleton = ({ className, ...props }: ComponentProps<'div'>) => (
  <div aria-hidden className={cn('bg-sunken animate-pulse rounded-lg', className)} {...props} />
)

export const Tabs = T.Root
export const TabPanel = ({ className, ...props }: ComponentProps<typeof T.Content>) => (
  <T.Content className={cn('mt-5', className)} {...props} />
)
export const TabList = ({ tabs, label }: { tabs: [value: string, label: string][]; label: string }) => (
  <T.List aria-label={label} className="border-line flex gap-1 overflow-x-auto border-b">
    {tabs.map(([value, text]) => (
      <T.Trigger
        key={value}
        value={value}
        className="text-muted data-[state=active]:border-accent data-[state=active]:text-ink -mb-px border-b-2 border-transparent px-3 py-2 text-sm font-medium whitespace-nowrap"
      >
        {text}
      </T.Trigger>
    ))}
  </T.List>
)

interface SegmentedProps<V extends string> {
  value: V
  onChange: (v: V) => void
  options: [value: V, label: string][]
  label: string
}

/** One choice out of a few. Arrow keys move between options. */
export function Segmented<V extends string>({ value, onChange, options, label }: SegmentedProps<V>) {
  return (
    <ToggleGroup.Root
      type="single"
      value={value}
      onValueChange={(v) => v && onChange(v as V)}
      aria-label={label}
      className="bg-sunken inline-flex max-w-full overflow-x-auto rounded-lg p-0.5"
    >
      {options.map(([v, text]) => (
        <ToggleGroup.Item
          key={v}
          value={v}
          className="text-muted data-[state=on]:bg-surface data-[state=on]:text-ink h-8 rounded-md px-3 text-sm font-medium whitespace-nowrap data-[state=on]:shadow-sm"
        >
          {text}
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  )
}

export const Chip = ({ className, ...props }: ComponentProps<'button'> & { 'aria-pressed': boolean }) => (
  <button
    type="button"
    className={cn(
      'border-line text-muted aria-pressed:border-accent aria-pressed:text-ink h-8 rounded-full border px-3 text-sm',
      className,
    )}
    {...props}
  />
)

const TERMS = {
  var: 'Value-at-Risk: on 95% of days the loss should stay below this amount. On the other 5% it can be larger, so it is not a maximum loss.',
  var99: 'The same idea with 99%: a loss this large or larger is expected on about 1 day in 100.',
  es: 'Expected shortfall: the average loss on the days that are worse than the VaR.',
  volatility: 'How much the value typically swings over a year. Higher means a bumpier ride, in both directions.',
  hhi: 'Herfindahl index: the sum of squared weights. 1 is a single holding; ten equal holdings give 0.10.',
  diversification:
    'The average volatility of the holdings divided by the volatility of the portfolio. Above 1, holdings partly cancel each other out.',
  concentration: 'The share of the portfolio in its largest holding.',
  riskShare: 'How much of the day-to-day movement comes from this holding. It can be well above its share of the value.',
  correlation: '+1 means two holdings always move together, 0 means no link, −1 means they move in opposite directions.',
  probability: "The model's estimated chance of this outcome over its horizon, adjusted so that it matches past frequencies.",
  sentiment: 'Average tone of the last week of headlines, from −1 (negative) to +1 (positive), scored by FinBERT.',
  pnl: 'Current value minus what you paid, based on your average cost. Dividends and fees are not included.',
  logloss: 'Measures how good the probabilities are, not just the top pick. Lower is better.',
  calibration: 'The average gap between stated probabilities and what actually happened. 0 is perfect.',
} as const

export type TermKey = keyof typeof TERMS

export const Hint = ({ children, label }: { children: ReactNode; label: string }) => (
  <Tooltip.Root>
    <Tooltip.Trigger asChild>
      <button type="button" aria-label={label} className="text-muted inline-flex align-[-2px]">
        <Info className="size-3.5" aria-hidden />
      </button>
    </Tooltip.Trigger>
    <Tooltip.Portal>
      <Tooltip.Content
        sideOffset={6}
        collisionPadding={12}
        className="bg-ink text-surface z-50 max-w-72 rounded-lg px-3 py-2 text-sm shadow-lg"
      >
        {children}
      </Tooltip.Content>
    </Tooltip.Portal>
  </Tooltip.Root>
)

/** A label followed by a one-sentence definition on hover, focus or tap. */
export const Term = ({ k, children }: { k: TermKey; children: ReactNode }) => (
  <span className="inline-flex items-center gap-1">
    {children}
    <Hint label={`What does this mean: ${typeof children === 'string' ? children : k}`}>{TERMS[k]}</Hint>
  </span>
)
