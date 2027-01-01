export type Action = 'buy' | 'hold' | 'sell'
export type Direction = 'down' | 'flat' | 'up'
export type PriceRange = '1m' | '3m' | '6m' | '1y' | '5y' | 'max'
export type VarMethod = 'historical' | 'parametric' | 'monte_carlo'
export type Currency = 'USD' | 'INR'

export interface User {
  id: number
  email: string
  name: string | null
  avatar_url: string | null
  role: 'user' | 'demo' | 'admin'
  scopes: string[]
  default_currency: Currency
  identities: { provider: string; email: string; created_at: string }[]
}

export interface Instrument {
  symbol: string
  name: string
  sector: string
  exchange: string
  currency: Currency
}
export type SearchResult = Instrument & { tracked: boolean }

export interface PriceBar {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
}

export interface PriceSeries {
  ticker: string
  prices: PriceBar[]
  last_updated: string | null
  stale: boolean
}

export interface Quote {
  ticker: string
  price: number
  previous_close: number | null
  source: 'delayed' | 'close'
  currency: Currency
}

export interface Signal {
  ticker: string
  date: string
  horizon_days: number
  prediction: Direction
  action: Action
  probability: number
  probabilities: Record<Direction, number>
  model_version: string
  disclaimer: string
}

export interface Contribution {
  feature: string
  label: string
  value: number | null
  format: 'number' | 'percent' | 'ratio'
  shap: number
  lean: 'buy' | 'sell'
  caption: string
}

export interface Explanation {
  ticker: string
  as_of: string
  model_version: string
  prediction: Action
  explained_class: Direction
  probabilities: Record<Direction, number>
  base_value: number
  contributions: Contribution[]
  disclaimer: string
}

export interface SentimentDay {
  date: string
  mean_score: number
  n_headlines: number
  pos_share: number
  neg_share: number
}

export interface Headline {
  title: string
  source: string
  url: string | null
  published_at: string
  label: 'positive' | 'neutral' | 'negative' | null
  score: number | null
}

export interface SentimentSeries {
  ticker: string
  daily: SentimentDay[]
  headlines: Headline[]
  last_available: string | null
}

export interface ForecastPoint {
  date: string
  ets: number
  naive: number
  lower80: number
  upper80: number
  lower95: number
  upper95: number
}

interface ModelError {
  mae: number
  mape: number
  direction_accuracy: number | null
}

export interface Forecast {
  ticker: string
  last_close: number
  last_date: string
  forecast: ForecastPoint[]
  evaluation: {
    window_days: number
    naive: ModelError
    ets: ModelError
    ets_beats_naive: boolean
    mae_improvement_pct: number
  }
  note: string
}

export interface Holding {
  id: number
  ticker: string
  quantity: number
  avg_price: number
}

export interface Portfolio {
  id: number
  name: string
  base_currency: Currency
  created_at: string | null
  holdings: Holding[]
}

export type RowSignal = Omit<Signal, 'disclaimer'> & { drivers: Contribution[] }

export interface MarketRow {
  ticker: string
  name: string
  sector: string
  currency: Currency
  price: number | null
  price_date: string | null
  day_change_pct: number | null
  signal: RowSignal | null
  sentiment: { score: number; n_headlines: number } | null
}

export interface Position extends MarketRow {
  id: number
  quantity: number
  avg_price: number
  value: number | null
  weight: number | null
  pnl: number | null
  pnl_pct: number | null
}

export interface Overview {
  id: number
  name: string
  base_currency: Currency
  total_value: number
  total_cost: number
  pnl: number
  day_change: number
  day_change_pct: number | null
  as_of: string | null
  stale: boolean
  positions: Position[]
}

export type WatchRow = MarketRow & { sparkline: number[] }

export interface VarFigure {
  pct: number
  amount: number
  es_pct: number
  es_amount: number
}

interface RiskBase {
  method: VarMethod
  total_value: number
  as_of: string
  insufficient_history: string[]
  stale_prices: string[]
  missing_prices: string[]
  concentration: { largest_ticker: string; largest_share: number; top3_share: number; hhi: number }
  sector_exposure: { sector: string; share: number }[]
}

export interface RiskUnavailable extends RiskBase {
  available: false
}

export interface RiskReport extends RiskBase {
  available: true
  covered_value: number
  n_observations: number
  var: Record<VarMethod, Record<'95' | '99', VarFigure>>
  volatility_annual: number
  diversification_ratio: number
  contributions: {
    ticker: string
    weight: number
    risk_share: number
    component_var_95: number
    volatility_annual: number
  }[]
  correlation: { tickers: string[]; matrix: number[][]; average: number } | null
  histogram: { from: number; to: number; count: number }[]
  histogram_source: string
}
export type Risk = RiskReport | RiskUnavailable

export type Json = string | number | boolean | null | Json[] | { [k: string]: Json }

export interface Summary {
  text: string
  figures: { [k: string]: Json }
  fallback_used: boolean
  model_name: string | null
  created_at: string
  cached: boolean
}

export interface SummaryState {
  summary: Summary | null
  quota: { limit: number; remaining: number; resets_at: string }
}

interface Scores {
  accuracy: number
  macro_f1: number
  log_loss?: number
  n?: number
}

export interface DirectionEdge {
  directional_accuracy: number
  always_up_accuracy: number
  t_stat: number
  reliable: boolean
}

export interface ModelCard {
  version: string
  trained_at: string
  train_end_date: string
  horizon_days: number
  features: { feature: string; label: string }[]
  thresholds: { buy: number; sell: number }
  metrics: {
    holdout: Scores
    cv: Scores & { folds: number }
    direction: DirectionEdge
    cv_direction: DirectionEdge
    ece: number
    reliability: { confidence: number; accuracy: number; n: number }[]
    class_balance: Record<Direction, number>
    data: { rows: number; tickers: number; start: string; end: string; holdout_start: string }
    sentiment_experiment: {
      covered_days: number
      use: boolean
      reason: string
      gain?: number
      test_rows?: number
      log_loss?: { price: number; price_and_sentiment: number }
    }
    global_importance: { feature: string; label: string; importance: number }[]
  }
  baselines: Record<string, { holdout: Scores; cv: Scores }>
}

export interface JobRun {
  id: number
  job_name: string
  status: 'queued' | 'running' | 'success' | 'failed'
  created_at: string
  started_at: string | null
  duration_s: number | null
  params: Record<string, Json> | null
  details: Record<string, Json> | null
}

export interface AdminJobs {
  jobs: { name: string; schedule: string; last_run: JobRun | null }[]
  recent: JobRun[]
}

export interface AdminStats {
  users: number
  portfolios: number
  summaries: number
  summaries_fallback: number
  headlines: number
  headlines_unscored: number
  signals_as_of: string | null
  freshness: {
    exchange: string
    tickers: number
    with_prices: number
    newest: string | null
    oldest: string | null
    stale: boolean
  }[]
  models: {
    version: string
    trained_at: string
    train_end_date: string
    is_active: boolean
    holdout: Scores
    baseline: Scores
  }[]
  provider_calls: { provider: string; calls: number; errors: number }[]
  latency_ms: { requests: number; p50: number; p95: number } | null
}
