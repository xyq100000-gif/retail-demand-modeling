"""An arrival decision with a charge for inventory still unsold in future periods."""

import numpy as np

from .dispatch import counts, apportion, natural


def carry_order(history, available, pipeline, capacity, lead, ratio, periods, window=16):
    """Solve the finite FIFO exposure surrogate exactly for one order.

    In each historical path benefit attaches only to an immediate sale at
    arrival. A unit still on hand incurs one charge at each successive week
    end until consumed or until the end of the exposure window. Future
    receipts cannot jump ahead of it in FIFO order.

    repeat is a *weight* for the arrival event. The repeated columns are not
    extra data. The highest weighted hit counts have first claim on capacity.
    """
    x, stock, pipe = counts(history, 2), counts(available, 1), counts(pipeline, 2)
    capacity, lead, ratio, periods, window = map(
        natural, (capacity, lead, ratio, periods, window)
    )
    if (
        not periods
        or not ratio
        or not window
        or len(x) != len(stock)
        or pipe.shape != (len(x), max(0, lead - 1))
        or ratio > 100
    ):
        raise ValueError("Check horizon, state and ratio")
    width = window + lead + periods - 1
    if x.shape[1] < width:
        raise ValueError("Not enough complete paths")
    x = x[:, -width:]
    balance = stock[:, None]
    for j in range(lead):
        balance = np.maximum(balance - x[:, j : j + window], 0)
        if j < lead - 1:
            balance += pipe[:, j : j + 1]
    net = -balance
    blocks = []
    for j in range(periods):
        net = net + x[:, lead + j : lead + j + window]
        # A unit that sells by this date avoids one charge. At arrival it
        # also saves the lost-sales penalty.
        blocks.extend([np.maximum(net, 0)] * (1 + ratio if j == 0 else 1))
    quantiles = np.sort(np.hstack(blocks), axis=1)
    # All j with at least periods*window + 1 weighted hits have positive gain.
    steps = quantiles[:, : ratio * window]
    if int(steps[:, -1].sum()) <= capacity:
        return steps[:, -1].copy()
    totals = steps.sum(axis=0)
    cut = int(np.searchsorted(totals, capacity, side="left"))
    accepted = steps[:, cut - 1] if cut else np.zeros(len(x), dtype=np.int64)
    return accepted + apportion(steps[:, cut] - accepted, capacity - int(accepted.sum()))
