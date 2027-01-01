import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '@/auth/store'
import PriceChart from '@/components/charts/PriceChart'
import ShapBars from '@/components/charts/ShapBars'
import { AddHoldingDialog } from '@/components/forms/dialogs'
import { SignalBadge } from '@/components/signal'
import { ErrorBoundary } from '@/components/states'
import SummaryPanel from '@/components/summary/SummaryPanel'
import RiskTab from '@/routes/RiskTab'
import { mockApi, show, USER } from './utils'

beforeEach(() => useAuth.setState({ status: 'in', token: 't', user: USER }))

describe('adding a holding', () => {
  const AAPL = { symbol: 'AAPL', name: 'Apple', sector: 'Technology', exchange: 'US', currency: 'USD', tracked: true }

  it('checks the form first, then sends numbers', async () => {
    const calls = mockApi({
      'GET /instruments/search?q=app': { body: [AAPL] },
      'POST /portfolios/7/holdings': { status: 201, body: { id: 1, ticker: 'AAPL', quantity: 2.5, avg_price: 100 } },
    })
    const close = vi.fn()
    show(<AddHoldingDialog open onOpenChange={close} portfolioId={7} currency="USD" />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText('Pick a stock from the list')).toBeInTheDocument()
    expect(screen.getByText('Enter a quantity')).toBeInTheDocument()

    await user.type(screen.getByRole('combobox'), 'app')
    await user.click(await screen.findByRole('option', { name: /AAPL/ }))
    await user.type(screen.getByLabelText('Quantity'), '0')
    await user.type(screen.getByLabelText('Average cost per share'), '100')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByText('Must be more than 0')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)

    await user.clear(screen.getByLabelText('Quantity'))
    await user.type(screen.getByLabelText('Quantity'), '2.5')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    await waitFor(() => expect(close).toHaveBeenCalledWith(false))
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ ticker: 'AAPL', quantity: 2.5, avg_price: 100 })
  })

  it('keeps the dialog open and shows why the server refused', async () => {
    mockApi({ 'POST /portfolios/7/holdings': { status: 409, body: { error: { message: 'AAPL is already in this portfolio' } } } })
    const close = vi.fn()
    show(<AddHoldingDialog open onOpenChange={close} portfolioId={7} currency="USD" ticker="AAPL" />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Quantity'), '1')
    await user.type(screen.getByLabelText('Average cost per share'), '1')
    await user.click(screen.getByRole('button', { name: 'Add' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('already in this portfolio')
    expect(close).not.toHaveBeenCalled()
  })
})

describe('charts', () => {
  const nothing = { body: { ticker: 'AAPL', prices: [], last_updated: null, stale: true } }
  const noNews = { body: { ticker: 'AAPL', daily: [], headlines: [], last_available: null } }

  it('say so when there are no prices', async () => {
    mockApi(Object.fromEntries(['1y', '5y', '6m', 'max'].flatMap((r) => [[`GET /stocks/AAPL/prices?range=${r}`, nothing], [`GET /stocks/AAPL/sentiment?range=${r}`, noNews]])))
    show(<PriceChart ticker="AAPL" currency="USD" />)
    expect(await screen.findByText(/no prices/i)).toBeInTheDocument()
  })

  it('offer a retry after an error', async () => {
    mockApi({})
    show(<PriceChart ticker="AAPL" currency="USD" />)
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('explain missing risk figures', async () => {
    mockApi({
      'GET /portfolios/7/risk?method=historical': {
        body: { available: false, insufficient_history: ['NEW'], missing_prices: [], stale_prices: [], concentration: {}, sector_exposure: [] },
      },
    })
    show(<RiskTab id={7} currency="USD" />)
    expect(await screen.findByText('Not enough price history yet')).toBeInTheDocument()
    expect(screen.getByText(/left out of risk: NEW/)).toBeInTheDocument()
  })

  it('write the direction of each SHAP bar in words', () => {
    const item = { feature: 'f', label: 'RSI', value: 71, format: 'number' as const, shap: -0.2, lean: 'sell' as const, caption: 'RSI is high' }
    show(<ShapBars items={[item]} action="buy" />)
    expect(screen.getByText(/works against Buy/)).toBeInTheDocument()
    expect(screen.getByText('−0.200')).toBeInTheDocument()
  })
})

describe('summary', () => {
  const quota = (remaining: number) => ({ limit: 5, remaining, resets_at: new Date(Date.now() + 7.2e6).toISOString() })
  const summary = { text: 'First part.\n\nSecond part.', figures: { 'total value': '$100' }, fallback_used: true, created_at: '2026-01-01T00:00:00Z' }

  it('labels the fallback and lists the figures used', async () => {
    mockApi({
      'GET /portfolios/7/summary': { body: { summary: null, quota: quota(5) } },
      'POST /portfolios/7/summary?regenerate=false': { body: { summary, quota: quota(4) } },
    })
    show(<SummaryPanel portfolioId={7} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Explain my portfolio' }))
    expect(await screen.findByText(/This is a standard summary/)).toBeInTheDocument()
    expect(screen.getByText('Second part.')).toBeInTheDocument()
    expect(screen.getByText('$100')).toBeInTheDocument()
    expect(screen.getByText(/4 of 5 summaries left today/)).toBeInTheDocument()
  })

  it('stops at the daily limit and says when it resets', async () => {
    mockApi({ 'GET /portfolios/7/summary': { body: { summary, quota: quota(0) } } })
    show(<SummaryPanel portfolioId={7} />)
    expect(await screen.findByRole('button', { name: 'Regenerate' })).toBeDisabled()
    expect(screen.getByText(/resets in 2 hours/)).toBeInTheDocument()
  })
})

it('signal badges have text and an icon, not only a colour', () => {
  const { container } = show(<SignalBadge action="sell" />)
  expect(within(container).getByText('Sell')).toBeInTheDocument()
  expect(container.querySelector('svg')).toBeInTheDocument()
})

it('a crash shows the recovery page instead of a blank screen', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  const Broken = () => {
    throw new Error('boom')
  }
  show(
    <ErrorBoundary>
      <Broken />
    </ErrorBoundary>,
  )
  expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
})
