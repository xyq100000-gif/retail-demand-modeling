"""A falsifiable switching rule for use across the two catalogues."""

from collections import deque
import numpy as np

from .dispatch import apportion, GROUPS

EXPERTS = ("tsb", "mean24", "emp26", "season_trim", "season_tsb", "tsb75")
LOOKBACK = 8


class Tracker:
    """Each candidate has its own outstanding deliveries and past costs.

    Only a target level can be borrowed. The actual policy keeps its own
    stock even when the winning candidate changes.
    """

    def __init__(self, opening, groups, ratio):
        self.n, self.lead = opening.shape
        self.ratio = ratio
        self.groups = groups
        self.losses = deque(maxlen=LOOKBACK)
        shape = (len(EXPERTS), self.n)
        self.stock = np.zeros(shape, dtype=np.int64)
        self.pipe = deque([np.broadcast_to(col, shape).copy() for col in opening.T])

    def decide(self, levels, cap):
        ranking = np.zeros((len(EXPERTS), len(GROUPS)), dtype=np.int64)
        for incurred in self.losses:
            ranking += incurred
        pick = ranking.argmin(axis=0)
        choices = tuple(EXPERTS[j] for j in pick)
        selected = np.choose(pick[self.groups], [levels[k] for k in EXPERTS])
        if self.lead:
            self.stock += self.pipe.popleft()
        position = self.stock + sum(self.pipe, 0)
        orders = np.stack(
            [
                apportion(np.maximum(levels[k] - position[i], 0), cap)
                for i, k in enumerate(EXPERTS)
            ]
        )
        if self.lead:
            self.pipe.append(orders)
        else:
            self.stock += orders
        return selected, choices

    def close(self, observed):
        served = np.minimum(self.stock, observed)
        self.stock -= served
        costs = self.stock + (observed - served) * self.ratio
        self.losses.append(
            np.stack(
                [costs[:, self.groups == g].sum(axis=1) for g in range(len(GROUPS))], axis=1
            )
        )
