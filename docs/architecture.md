# Architecture

## Parts

| Part | Code | Job |
|---|---|---|
| Web | `frontend/` | React app. Nginx or Vercel serves it and forwards `/api` |
| API | `backend/app/main.py` | Sign-in, portfolios, risk, and reading stored results. Stateless, so it can run several times |
| Worker | `backend/app/worker/` | Scheduled jobs. Must run exactly once |
| Postgres | `backend/app/models/tables.py` | All data, the job queue and the model versions |
| Redis | `backend/app/core/cache.py` | Shared cache and rate limits. Optional with one API process |

## What the worker does

| Job | When | Then |
|---|---|---|
| `ingest_prices` | Weekdays after the NSE close (16:15 IST) and the US close (16:45 New York) | `build_signals`, `risk_snapshots` |
| `ingest_news` | Every 45 minutes | `score_sentiment` |
| `risk_snapshots` | Also nightly | |
| `retrain_model` | First Sunday of the month | `build_signals` |
| `cleanup` | Daily | |
| `backfill_ticker` | When someone adds a stock we don't track | |

Jobs are rows in `job_runs`. The scheduler, the admin page and the API all add rows; the worker takes them one at a time. That keeps memory low, prevents overlapping jobs, and gives the admin page its history.

## Decisions worth knowing

**Requests never wait for a data provider, with two exceptions.** Search and the delayed quote call out, with short timeouts and a cache. Everything else comes from the database, so a provider outage means older data and a banner, not an error.

**News counts from the day it could first be traded on.** A headline published after the close belongs to the next trading day (`sentiment.py`). Without this rule the model would learn from news it couldn't have had.

**Prices are stored adjusted for splits and dividends.** When an update shows that older prices were re-adjusted, the whole history of that stock is reloaded. Otherwise a split would look like a crash.

**The LLM never calculates.** `summary.py` computes the figures, asks for prose, then checks every number in the answer against those figures. One retry, then a template. Headlines are not sent, so a headline can't smuggle in instructions.

**A new model must earn its place.** The monthly retrain measures how much the candidate beats its own simple baseline, and does the same for the live model. The candidate goes live unless that margin has shrunk noticeably (`ml/registry.py`).

## Sign-in and sessions

1. The API runs the OAuth flow with state, nonce and PKCE. Only verified email addresses are accepted.
2. It sets a refresh token in an HttpOnly cookie. Only a hash is stored.
3. The app trades the cookie for a 15-minute access token, which it keeps in memory only.
4. Each refresh replaces the cookie. If an old one turns up again, the whole session is revoked, because someone may have copied it.

Requests that use the cookie must come from an allowed origin and carry a custom header, which blocks cross-site requests. Every portfolio query filters by owner, and someone else's portfolio answers 404.

Two accounts with the same verified email become one user. Accounts with different addresses can be connected in Settings.

## Limits

| What | Limit |
|---|---|
| General requests | 120 a minute per user (per address for demo visitors and signed-out callers) |
| Starting a sign-in | 10 a minute per address |
| Summaries | 5 a day per user; 3 a day for the whole demo account |
| Per user | 10 portfolios, 50 holdings each, 50 watched stocks |
| Stocks tracked in total | 200 |

Restoring a session counts as a general request, because it happens on every page load.

Behind Vercel and Render, the visitor's address comes from a header that a determined caller can fake, so per-address limits there are a speed bump rather than a wall. The single-server setup doesn't have this gap.

## Operations

- `/health` answers if the process runs. `/ready` also checks the database and Redis, and reports the age of the data.
- Logs are JSON, one line per request, with an ID that also appears in error messages and the `X-Request-ID` header.
- The admin page shows job results, data age per exchange, provider calls and errors, response times and model versions.
- Set `SENTRY_DSN` to collect errors. Cookies, headers, bodies and local variables are not sent.
- Run `alembic upgrade head` once per release, before the new version starts. Docker Compose and the Render blueprint both do this.

## Differences from the design document

| Design | Here | Why |
|---|---|---|
| React 18 | React 19, Router 7 | The project already used them |
| `instruments` table with integer IDs | `tickers`, keyed by symbol | Already in use; the symbol is unique and readable |
| Separate `adj_close` column | `close` is the adjusted price | One price series, so nothing can mix the two |
| `APP_ENV`, `LLM_API_KEY`, `MARKET_API_KEY` and similar | `ENV`, `GEMINI_API_KEY`, and one key per provider | Keeps existing `.env` files working and allows a fallback provider with its own key |
| `shap` library at runtime | LightGBM's built-in SHAP values | Same numbers (a test compares them) without the heavy dependency |
| Finnhub as main price source | yfinance | Finnhub's free plan doesn't include price history |
| All auth endpoints at 10 a minute | Session refresh uses the general limit | Ten page reloads in a minute would have locked people out |
