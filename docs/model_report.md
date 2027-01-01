# Signal model: methodology and results

> Educational tool, not financial advice. The numbers come from `docs/metrics_h1.json` and `docs/metrics_h5.json`, written by `python -m app.ml.train --horizon N` on 1 January 2027.

## Summary

Stock direction over a day or a week is close to unpredictable from price and volume. On a year of unseen data the 5-day model picks the right one of three outcomes 40.9% of the time, against 39.4% for always naming the most common one. Asked only for up or down, it is right 50.6% of the time, against 50.5% for always saying up. That second gap is too small to tell apart from luck (t = 1.1).

Its stated probabilities are trustworthy, and the app shows them next to every signal. Adding news tone made the model slightly worse, so the live model doesn't use it.

## Data and target

- 60 large companies, 50 listed in the US and 10 in India. Daily prices adjusted for splits and dividends, from yfinance. 108,790 labelled rows from September 2019 to December 2026, pooled into one model.
- Target: the return over the next N trading days, in three classes. "Flat" means within ±0.5 × (20-day volatility) × √N, so the band fits how much each stock normally moves, using only what was known on that day.
- Class balance at 5 days: down 27%, flat 40%, up 33%.
- The app shows the 5-day model (`SIGNAL_HORIZON`). The 1-day model is trained and tested for comparison only.

## Features

21 measures, all computed from data up to that day's close: RSI, MACD (line, signal, histogram), momentum over 5, 10 and 20 days, moving-average ratios, 20-day volatility, short against long volatility, average true range, position within the Bollinger bands, daily range, volume against its average, on-balance volume, and the last three daily returns.

One function (`app/ml/features.py`) builds them for training and for live use. Tests check that changing future prices never changes earlier features, and that a short history gives the same features as a full one.

## How it was tested

1. The last 252 trading days are a **holdout**, never used to choose anything about the model.
2. Eight configurations compete in **walk-forward validation** on the earlier data: always train on the past and test on the following six months, with a gap of at least 5 trading days so that labels can't overlap.
3. Probabilities are calibrated (Platt scaling) on those validation predictions, which all precede the holdout.
4. The chosen configuration is compared with the baselines, once, on the holdout.
5. The live model is then refitted on all data.

## Results

### 5 days (live)

| Model | Validation accuracy | Validation log-loss | Holdout accuracy | Holdout macro-F1 | Holdout log-loss |
|---|---|---|---|---|---|
| **LightGBM, calibrated** | | | **0.409** | **0.294** | **1.0797** |
| LightGBM | 0.415 | 1.0725 | 0.408 | 0.301 | 1.0805 |
| Logistic regression | 0.417 | 1.0720 | 0.403 | 0.300 | 1.0820 |
| Always the most common class | 0.398 | 1.0855 | 0.394 | 0.189 | 1.0930 |
| Same as the last 5 days | 0.342 | n/a | 0.338 | 0.333 | n/a |

### 1 day (comparison only)

| Model | Validation accuracy | Validation log-loss | Holdout accuracy | Holdout log-loss |
|---|---|---|---|---|
| LightGBM, calibrated | | | 0.434 | 1.0683 |
| LightGBM | 0.446 | 1.0551 | 0.436 | 1.0676 |
| Logistic regression | 0.442 | 1.0570 | 0.433 | 1.0689 |
| Always the most common class | 0.440 | 1.0735 | 0.429 | 1.0799 |

### Reading them

- **The edge is small and mostly about volatility.** 20-day volatility matters more than twice as much as any other feature. The model is better at telling quiet weeks from busy ones than up from down.
- **LightGBM and logistic regression are about equal.** Logistic regression was marginally better in validation and marginally worse on the holdout.
- **The sample is smaller than it looks.** 5-day labels overlap and stocks move together, so 14,590 holdout rows carry far less information than that number suggests. The direction test accounts for the overlap.
- **The model almost never ranks "down" first** (22 of 14,590 times). "Hold" therefore doesn't mean a stock is safe.
- **Probabilities are honest.** On the holdout they differ from what happened by 1.6 percentage points on average.

### 1-day backtest (rough check)

Hold a stock for a day whenever the 1-day model says "up", otherwise hold cash, and pay 0.05% per trade. Equal weights, holdout year:

| | Strategy | Buy and hold |
|---|---|---|
| Return | +2.4% | +5.2% |
| Yearly volatility | 3.2% | 11.5% |
| Sharpe ratio | 0.75 | 0.50 |
| Largest drop | −1.1% | −8.6% |

The strategy held stocks only 9% of the time, so it earned less and swung less. One year and so few positions are not evidence of an edge: the same model is no better than "always up" at calling direction (50.0% against 49.9%, t = 0.5).

## Does news help?

We collected 30,543 headlines on the 50 US stocks from August to December 2026 and scored them with FinBERT. News counts from the first trading day whose close came after it was published.

On the days with news, we trained the same model twice, with and without four news features (the day's tone, its 3-day average, its change, and the number of headlines), and tested both on 2,400 later rows:

| | Log-loss (lower is better) |
|---|---|
| Prices and volume | **1.0806** |
| Plus news tone | 1.0891 |

News made the estimates worse, so the live model leaves it out. The 1-day model gives the same answer by a smaller margin. This is a weak test: 92 trading days from one market period can't rule out that news would help with a longer history. It runs again at every retraining, and news features are switched on only if they win.

## From probabilities to signals

Probabilities for a 5-day move rarely leave the 25 to 50% range, so waiting for 50% would mean no signals at all. The app shows:

- **Buy** when the chance of a rise is at least 38%
- **Sell** when the chance of a fall is at least 30%
- **Hold** otherwise

The cut-offs sit near the top tenth of each class's probabilities on the holdout year. They were chosen by looking at how those probabilities are spread, not at which calls turned out right, and how often the resulting calls are right has not been tested separately. For scale: 29% of holdout rows were falls, so a Sell signal means slightly more likely than usual, not likely.

## Explanations

SHAP values come from LightGBM itself (`pred_contrib`) and match the `shap` library in a test. For a Hold signal the app also says whether a feature leans toward Buy or Sell. Captions are filled-in templates, not LLM text.

## Price projection

`GET /stocks/{ticker}/forecast` shows damped exponential smoothing next to "tomorrow equals today", with the error of each over the last 60 days. The smoothing parameters are fixed before that window. The projection usually loses or ties, which is normal for stock prices, and the app says which.

## Limitations

- **Survivorship bias.** The list contains companies that are large today. Those that shrank or failed are missing, which flatters the results.
- **One period.** About seven years, mostly rising markets.
- **Costs** appear only in the 1-day backtest, as a flat 0.05% per trade.
- **One model for all stocks** assumes the same patterns hold across sectors and across both countries.
- **Stocks people add themselves** get signals too, but were not part of any test.

## Reproduce

```bash
cd backend
pip install -r requirements-worker.txt
python -m app.ml.train --horizon 5     # about 6 minutes; writes app/ml/artifacts/ and docs/metrics_h5.json
python -m app.jobs signals             # today's signal for every stock
```
