"""Platt calibration: one sigmoid per class on the log-odds, then renormalise. Fitting needs scikit-learn;
applying it (in the API and worker) doesn't."""

import numpy as np


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_platt(y: np.ndarray, proba: np.ndarray) -> list[list[float]]:
    """y and proba must come from data the model was not trained on. Returns [[slope, intercept] per class]."""
    from sklearn.linear_model import LogisticRegression

    out = []
    for c in range(proba.shape[1]):
        lr = LogisticRegression(C=1e6).fit(_logit(proba[:, [c]]), (y == c).astype(int))
        out.append([float(lr.coef_[0, 0]), float(lr.intercept_[0])])
    return out


def apply_platt(proba: np.ndarray, params: list[list[float]] | None) -> np.ndarray:
    if not params:
        return proba
    a, b = np.array(params).T
    p = 1 / (1 + np.exp(-(a * _logit(proba) + b)))
    return p / p.sum(axis=1, keepdims=True)
