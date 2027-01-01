# Model card: 5-day signal model

The app shows the same information, always for the live model, at `/model-card`. Methods and full results are in the [model report](model_report.md).

| | |
|---|---|
| Version | `lgbm-h5-202701011825` |
| Type | LightGBM classifier with calibrated probabilities |
| Output | Chance that a stock rises, falls or barely moves over the next 5 trading days |
| Inputs | 21 measures of price, trend, volatility and volume |
| Training data | 108,790 daily records of 60 large US and Indian companies, September 2019 to December 2026 |
| Retraining | Monthly. A new version goes live only if its advantage over a simple guess hasn't shrunk noticeably |

## Intended use

Learning how such models work, and as one input when looking at a stock. Every signal comes with its probability, its reasons and the model's track record.

**Not for** automated trading, deciding how much to buy, or advice to other people.

## Quality on a year of unseen data

| | Model | Simple guess |
|---|---|---|
| Right outcome of three | 40.9% | 39.4% (always the most common) |
| Right direction, up or down | 50.6% | 50.5% (always up) |
| Log-loss, lower is better | 1.0797 | 1.0930 |
| Gap between stated and actual chances | 1.6 points | |

**It does not call direction reliably better than chance.**

## Where it fails

- It knows nothing about earnings dates, company results, interest rates, or events that haven't reached the price yet.
- It almost never ranks a fall as the most likely outcome. Hold doesn't mean safe.
- Companies that shrank or failed since 2019 are missing from its data, which flatters the results.
- It has mostly seen rising markets.
- Stocks outside the 60 it was trained on get signals too, and those haven't been tested.
- It ignores trading costs and taxes, which would outweigh an edge this small.

## News

FinBERT scores headlines for US companies. Adding that score to the model made it slightly worse on the 92 trading days available, so it is shown to people but not used by the model. FinBERT reads each headline alone, and can misjudge sarcasm, comparisons, and news about another company.

## People and fairness

The model uses market data only, no personal data. The largest risk is over-trust, so the app never shows a signal without its probability and a disclaimer.
