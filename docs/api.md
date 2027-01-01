# API

Base path `/api/v1`. Outside production, `/docs` has the full schemas and lets you try each call.

Send `Authorization: Bearer <access token>` except where marked **public**. Get a token from `POST /auth/demo` or `POST /auth/refresh`.

## Sign-in

| Call | Purpose |
|---|---|
| `GET /auth/providers` | **Public.** Which sign-in options are set up |
| `GET /auth/{google\|github}/login` | **Public.** Starts sign-in. `?link=true` connects the account to the current user |
| `GET /auth/{provider}/callback` | **Public.** Return address for the provider |
| `POST /auth/demo` | **Public.** Session for the shared read-only account |
| `POST /auth/refresh` | Trades the cookie for an access token and replaces the cookie |
| `POST /auth/logout` | Ends this session |
| `POST /auth/logout-all` | Ends every session of the user |

`demo`, `refresh` and `logout` need an allowed `Origin` and the header `X-Requested-With: fetch`.

## User

| Call | Purpose |
|---|---|
| `GET`, `PATCH`, `DELETE /users/me` | Profile, default currency, delete the account and its data |
| `GET /users/me/export` | Everything stored about the user |
| `DELETE /users/me/identities/{provider}` | Disconnect a sign-in option (not the last one) |

## Portfolios

| Call | Purpose |
|---|---|
| `GET`, `POST /portfolios` | List, create |
| `POST /portfolios/sample` | Create a ready-made example |
| `GET`, `PATCH`, `DELETE /portfolios/{id}` | Read, rename, delete |
| `POST /portfolios/{id}/holdings` | Add a holding. An unknown stock is looked up and its history loaded in the background |
| `PATCH`, `DELETE /portfolios/{id}/holdings/{holding_id}` | Change or remove a holding |
| `GET /portfolios/{id}/overview` | Positions with prices, profit, weights, signals and news tone |
| `GET /portfolios/{id}/history` | Daily value of today's holdings over the past year |
| `GET /portfolios/{id}/risk?method=` | `historical`, `parametric` or `monte_carlo` |
| `GET`, `POST /portfolios/{id}/summary` | Latest summary and quota; write one (`?regenerate=true` for a fresh text) |

## Stocks

| Call | Purpose |
|---|---|
| `GET /instruments`, `GET /instruments/search?q=` | Tracked stocks; search all US, NSE and BSE stocks |
| `GET`, `POST /watchlist`, `DELETE /watchlist/{ticker}` | Watchlist |
| `GET /stocks/{ticker}` | Name, sector, exchange, currency |
| `GET /stocks/{ticker}/prices?range=` | `1m`, `3m`, `6m`, `1y`, `5y`, `max` |
| `GET /stocks/{ticker}/quote` | Delayed quote, or the last close |
| `GET /stocks/{ticker}/signal` | Signal and probabilities |
| `GET /stocks/{ticker}/explain` | SHAP contributions with captions |
| `GET /stocks/{ticker}/sentiment?range=` | Daily news tone and recent headlines |
| `GET /stocks/{ticker}/forecast` | Five-day projection with 80% and 95% bands, next to a naive forecast |
| `GET /models/active` | **Public.** Live model, its test results and baselines |

## Admin and health

| Call | Purpose |
|---|---|
| `GET /admin/jobs`, `POST /admin/jobs/{name}/run` | Job history; queue a job |
| `GET /admin/stats` | Usage, data age, provider calls, model versions |
| `GET /health`, `GET /ready` | **Public.** Also available without the `/api/v1` prefix |

## Errors

```json
{ "error": { "code": "not_found", "message": "Portfolio not found", "request_id": "c9fa4a7df80540b3" } }
```

| Status | Meaning |
|---|---|
| 401 | No valid token |
| 403 | The account's role doesn't allow this |
| 404 | Doesn't exist, or belongs to someone else |
| 409 | Duplicate, or a limit on the number of items is reached |
| 422 | Invalid input; the message names the field |
| 429 | Too many requests; `Retry-After` gives the wait in seconds |
| 503 | Something the call depends on is unavailable |
