import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { Controller, useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { api } from '@/api/client'
import { useRefreshPortfolio, useUpdateHolding } from '@/api/hooks'
import type { Currency, Portfolio, Position } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Field, Input, Select } from '@/components/ui/form'
import TickerSearch from './TickerSearch'

// The same limits the API enforces, checked early for a faster answer
const amount = (what: string) =>
  z
    .string()
    .trim()
    .min(1, `Enter ${what}`)
    .refine((v) => Number.isFinite(Number(v)), 'Enter a number')
const quantity = amount('a quantity').refine((v) => Number(v) > 0, 'Must be more than 0').refine((v) => Number(v) <= 1e9, 'Too large')
const avgPrice = amount('your average cost').refine((v) => Number(v) >= 0, "Can't be negative").refine((v) => Number(v) <= 1e9, 'Too large')

export const holdingSchema = z.object({
  ticker: z.string().regex(/^[A-Z0-9.-]{1,20}$/, 'Pick a stock from the list'),
  quantity,
  avg_price: avgPrice,
})
type HoldingForm = z.infer<typeof holdingSchema>

const portfolioSchema = z.object({
  name: z.string().trim().min(1, 'Give it a name').max(100, 'Use at most 100 characters'),
  base_currency: z.enum(['USD', 'INR']),
})
type PortfolioForm = z.infer<typeof portfolioSchema>

const Actions = ({ busy, label, onCancel }: { busy: boolean; label: string; onCancel: () => void }) => (
  <div className="flex justify-end gap-2 pt-1">
    <Button onClick={onCancel}>Cancel</Button>
    <Button type="submit" variant="primary" disabled={busy}>
      {busy ? 'Saving…' : label}
    </Button>
  </div>
)

const FormError = ({ error }: { error: Error | null }) =>
  error && (
    <p role="alert" className="text-danger text-sm">
      {error.message}
    </p>
  )

interface PortfolioDialogProps {
  open: boolean
  onOpenChange: (o: boolean) => void
  defaultCurrency: Currency
  /** Rename this portfolio instead of creating one. */
  rename?: { id: number; name: string }
  onDone: (p: Portfolio) => void
}

export function PortfolioDialog({ open, onOpenChange, defaultCurrency, rename, onDone }: PortfolioDialogProps) {
  const form = useForm<PortfolioForm>({
    resolver: zodResolver(portfolioSchema),
    values: { name: rename?.name ?? '', base_currency: defaultCurrency },
  })
  const save = useMutation({
    mutationFn: (v: PortfolioForm) => (rename ? api.renamePortfolio(rename.id, v.name) : api.createPortfolio(v)),
    onSuccess: (p) => {
      form.reset()
      onOpenChange(false)
      onDone(p)
    },
  })
  const { errors } = form.formState
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={rename ? 'Rename portfolio' : 'New portfolio'}
      description={rename ? 'Holdings stay as they are.' : 'A portfolio holds stocks in one currency.'}
    >
      <form className="grid gap-4" noValidate onSubmit={form.handleSubmit((v) => save.mutate(v))}>
        <Field label="Name" error={errors.name?.message}>
          {(a) => <Input {...a} {...form.register('name')} placeholder="Long-term" autoComplete="off" />}
        </Field>
        {!rename && (
          <Field label="Currency" hint="US stocks trade in USD, NSE and BSE stocks in INR.">
            {(a) => (
              <Select {...a} {...form.register('base_currency')}>
                <option value="USD">US dollar (USD)</option>
                <option value="INR">Indian rupee (INR)</option>
              </Select>
            )}
          </Field>
        )}
        <FormError error={save.error} />
        <Actions busy={save.isPending} label={rename ? 'Save' : 'Create'} onCancel={() => onOpenChange(false)} />
      </form>
    </Dialog>
  )
}

interface AddHoldingProps {
  open: boolean
  onOpenChange: (o: boolean) => void
  portfolioId: number
  currency: Currency
  /** Skip the search when the stock is already known. */
  ticker?: string
}

export function AddHoldingDialog({ open, onOpenChange, portfolioId, currency, ticker }: AddHoldingProps) {
  const form = useForm<HoldingForm>({
    resolver: zodResolver(holdingSchema),
    defaultValues: { ticker: ticker ?? '', quantity: '', avg_price: '' },
  })
  const refresh = useRefreshPortfolio(portfolioId)
  const add = useMutation({
    mutationFn: (v: HoldingForm) =>
      api.addHolding(portfolioId, { ticker: v.ticker, quantity: Number(v.quantity), avg_price: Number(v.avg_price) }),
    onSuccess: (h) => {
      toast.success(`${h.ticker} added`)
      onOpenChange(false)
      return refresh()
    },
  })
  const { errors } = form.formState
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={ticker ? `Add ${ticker}` : 'Add holding'} description={`Prices are in ${currency}.`}>
      <form className="grid gap-4" noValidate onSubmit={form.handleSubmit((v) => add.mutate(v))}>
        {!ticker && (
          <Field label="Stock" error={errors.ticker?.message}>
            {(a) => (
              <Controller
                control={form.control}
                name="ticker"
                render={({ field }) => (
                  <TickerSearch
                    inputId={a.id}
                    invalid={a['aria-invalid']}
                    label="Stock"
                    placeholder="Symbol or company name"
                    onSelect={(r) => field.onChange(r.symbol)}
                  />
                )}
              />
            )}
          </Field>
        )}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Quantity" error={errors.quantity?.message}>
            {(a) => <Input {...a} {...form.register('quantity')} inputMode="decimal" autoComplete="off" />}
          </Field>
          <Field label="Average cost per share" error={errors.avg_price?.message}>
            {(a) => <Input {...a} {...form.register('avg_price')} inputMode="decimal" autoComplete="off" />}
          </Field>
        </div>
        <FormError error={add.error} />
        <Actions busy={add.isPending} label="Add" onCancel={() => onOpenChange(false)} />
      </form>
    </Dialog>
  )
}

const editSchema = holdingSchema.pick({ quantity: true, avg_price: true })

/** Saves optimistically: the table changes at once and rolls back if the server refuses. */
export function EditHoldingDialog({ portfolioId, position, onClose }: { portfolioId: number; position: Position; onClose: () => void }) {
  const form = useForm<z.infer<typeof editSchema>>({
    resolver: zodResolver(editSchema),
    defaultValues: { quantity: String(position.quantity), avg_price: String(position.avg_price) },
  })
  const update = useUpdateHolding(portfolioId)
  const { errors } = form.formState
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit ${position.ticker}`} description={position.name}>
      <form
        className="grid gap-4"
        noValidate
        onSubmit={form.handleSubmit((v) => {
          update.mutate({ id: position.id, quantity: Number(v.quantity), avg_price: Number(v.avg_price) })
          onClose()
        })}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="Quantity" error={errors.quantity?.message}>
            {(a) => <Input {...a} {...form.register('quantity')} inputMode="decimal" />}
          </Field>
          <Field label="Average cost per share" error={errors.avg_price?.message}>
            {(a) => <Input {...a} {...form.register('avg_price')} inputMode="decimal" />}
          </Field>
        </div>
        <Actions busy={false} label="Save" onCancel={onClose} />
      </form>
    </Dialog>
  )
}
