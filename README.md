# Explainable Portfolio Risk & Signal Dashboard

See how risky a portfolio is, what a model thinks of each stock, and exactly why it thinks so.

> Educational tool, not financial advice.

![Dashboard](docs/screenshots/dashboard.png)

| Stock page | Risk tab |
|---|---|
| ![Stock page](docs/screenshots/stock.png) | ![Risk tab](docs/screenshots/risk.png) |

- **Signals with reasons.** A LightGBM model gives a 5-day Buy, Hold or Sell view. SHAP values show what drove each one, in plain words.
- **Honest about quality.** Every stock page compares the model with a simple guess. Today it does not call direction reliably better than chance, and the app says so.
- **Portfolio risk.** Value at Risk by three methods, expected shortfall, risk contributions, correlation and concentration.
- **News tone.** FinBERT scores headlines, and the score sits under the price chart on the same time axis.
- **Written summaries.** An LLM explains the portfolio in prose. Every number it writes is checked against the app's own figures, and a template takes over if the check fails.

## How it fits together

```mermaid
flowchart LR
  B[Browser<br/>React app] -->|same site, /api| P[Nginx or Vercel]
  P --> A[FastAPI<br/>stateless]
  A --> D[(Postgres)]
  A --> R[(Redis<br/>cache, rate limits)]
  A -->|summaries| L[Gemini]
  A -->|sign-in| O[Google / GitHub]
  W[Worker<br/>one instance] --> D
  W -->|prices| Y[yfinance]
  W -->|headlines| F[Finnhub]
  W --- M[FinBERT, LightGBM, SHAP]
```

The API only reads precomputed results, so it stays small and fast. All heavy work (prices, news, FinBERT, signals, retraining) happens in the worker. Details: [docs/architecture.md](docs/architecture.md).

## Run it

### With Docker

```bash
cp .env.example .env         # set JWT_SECRET; the other keys are optional
docker compose up --build    # http://localhost:8080
```

The worker downloads prices and news and computes the first signals by itself, which takes several minutes. Once the prices are in, create the demo account:

```bash
docker compose exec worker python -m scripts.seed_demo
```

### For development

Needs Python 3.11 and Node 24.

```bash
cp .env.example .env                       # set JWT_SECRET

cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt        # add -r requirements-worker.txt to score news and retrain
alembic upgrade head
python -m scripts.seed_universe --demo     # prices, signals and the demo account
uvicorn app.main:app --reload              # http://localhost:8000/docs

cd ../frontend                             # in a second terminal
npm install && npm run dev                 # http://localhost:5173
```

Run the worker with `python -m app.worker.main`, or one job at a time with `python -m app.jobs <prices|news|sentiment|signals|risk|retrain|cleanup>`.

### Keys

| Key | Without it |
|---|---|
| `JWT_SECRET` | Sign-in doesn't work at all |
| `GOOGLE_CLIENT_ID` and `_SECRET`, `GITHUB_CLIENT_ID` and `_SECRET` | That sign-in button is hidden; the demo still works |
| `FINNHUB_API_KEY` | No news, and the last close instead of a delayed quote |
| `GEMINI_API_KEY` | Summaries use the built-in template |

Register `<API_BASE_URL>/api/v1/auth/google/callback` (and `/github/callback`) as the redirect address with each provider. With the development setup above that is `http://localhost:8000/api/v1/auth/google/callback`; with Docker it is `http://localhost:8080/...`.

All settings are described in [.env.example](.env.example). People listed in `ADMIN_EMAILS` get the Admin page after their next sign-in.

## Tests

```bash
cd backend  && ruff check . && mypy app && pytest -q
cd frontend && npm run lint && npm test && npm run build && npm run e2e
```

The browser tests start their own backend with made-up prices, so they need no keys and no network. Before the first run: `npx playwright install chromium`.

## Deploy

**Render and Vercel.** Create a Render blueprint from [deploy/render.yaml](deploy/render.yaml). Put the API's address in [frontend/vercel.json](frontend/vercel.json) and import `frontend/` into Vercel. Vercel forwards `/api`, so the session cookie stays on your own site. Set `FRONTEND_ORIGIN` and `API_BASE_URL` to the Vercel address. Finally, run `python -m scripts.seed_demo` once in the worker's shell.

**One server.** Set `DOMAIN`, `PUBLIC_URL` and `POSTGRES_PASSWORD` in `.env`, then:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.https.yml up -d --build
```

Caddy gets the HTTPS certificate. The server needs about 4 GB of memory, half of it for FinBERT.

**Backups.** Paid Render databases are backed up daily. On your own server, schedule:

```bash
docker compose exec -T db pg_dump -U app -Fc portfolio > backup-$(date +%F).dump
```

Model versions are stored in the database, so a database backup includes them.

## Five-minute demo

1. Open the app and choose **Try the demo**.
2. **Dashboard:** total value, the most you'd expect to lose on 95% of days, and the signals on each holding.
3. **Open portfolio, Risk tab:** compare NVDA's share of the value with its share of the risk. Switch between the three VaR methods.
4. **Open AAPL:** read the signal and the reasons for it. Then read the reality check, which says how far to trust it.
5. Turn on **5-day projection** in the chart to see how wide the honest range is.
6. Back in the portfolio, open **Summary** and choose **Explain my portfolio**. Open "Figures used" to see where each number came from.
7. Follow **How the model works and where it fails** in the footer.

## More

[Architecture](docs/architecture.md) · [API](docs/api.md) · [Model card](docs/model_card.md) · [Methods and results](docs/model_report.md) · [Original plan](PLAN.md)
