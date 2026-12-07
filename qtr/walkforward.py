"""Walk-forward analysis.

Every variant is a causal rule, so its daily return stream does not depend on when
the backtest starts. Walk-forward therefore only has to *select* a variant using
data available at each re-optimisation date and splice the selected variant's next
period. A switching cost is charged on the weight change at each switch.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .metrics import sharpe


def walk_forward(variant_returns: dict[str, pd.Series], variant_weights: dict[str, pd.DataFrame],
                 rf: pd.Series, first_test_year: int, last_test_year: int,
                 train_years: int | None = None, min_train_years: int = 4,
                 cost_bps: float = 5.0, ppy: int = 252) -> tuple[pd.Series, pd.DataFrame]:
    """Anchored (train_years=None) or rolling walk-forward with yearly re-selection.

    Returns the spliced out-of-sample return series and a table of the selection
    made each year with its in-sample and out-of-sample Sharpe.
    """
    R = pd.DataFrame(variant_returns)
    start = R.dropna(how="all").index[0]
    pieces, rows = [], []
    prev_name = None
    for year in range(first_test_year, last_test_year + 1):
        test = R.loc[str(year)]
        if test.empty:
            continue
        train_end = test.index[0] - pd.Timedelta(days=1)
        train_start = start if train_years is None else max(start, test.index[0] - pd.DateOffset(years=train_years))
        train = R.loc[train_start:train_end]
        if len(train) < min_train_years * ppy * 0.9:
            continue
        scores = {c: sharpe(train[c], rf.reindex(train.index), ppy) for c in R.columns}
        best = max(scores, key=lambda c: (np.nan_to_num(scores[c], nan=-9), c))
        oos = test[best].copy()
        if prev_name is not None and prev_name != best:
            w0 = variant_weights[prev_name].loc[:train_end].iloc[-1]
            w1 = variant_weights[best].loc[:train_end].iloc[-1]
            switch_cost = float((w1 - w0).abs().sum()) * cost_bps / 1e4
            oos.iloc[0] -= switch_cost
        pieces.append(oos)
        rows.append({"test_year": year, "selected": best, "train_sharpe": scores[best],
                     "oos_sharpe": sharpe(test[best], rf.reindex(test.index), ppy),
                     "oos_return": float((1 + test[best]).prod() - 1)})
        prev_name = best
    return pd.concat(pieces), pd.DataFrame(rows)
