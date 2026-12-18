"""Rolling orders, receipts, stock conservation and actual service by fixed group."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from .adaptive import Tracker
from .carry import carry_order
from .dispatch import GROUPS, apportion, dispatch, natural
from .panels import Panel
from .targets import targets

DIRECT = {
    "path12": (12, 0),
    "path24": (24, 0),
    **{f"floor{k}": (24, k) for k in (40, 55, 70, 85)},
}
CARRY = {f"carry{k}": k for k in (1, 2, 4, 8)}
SPECIAL = set(CARRY) | set(DIRECT)
SIMPLE = ("mean4", "mean24", "emp12", "emp26", "poisson", "nb12", "tsb", "tsb75")


@dataclass(frozen=True)
class Setting:
    label: str = "main"
    lead: int = 1
    ratio: int = 4
    percent: int = 100
    feedback: str = "recorded"

    def __post_init__(self):
        if natural(self.lead) > 2 or not natural(self.ratio) or not natural(self.percent):
            raise ValueError("Check lead, cost and capacity")
        if self.feedback not in ("recorded", "fulfilled", "clipped"):
            raise ValueError("Unknown information setting")


SETTINGS = (
    Setting(),
    Setting("tight", percent=85),
    Setting("loose", percent=115),
    Setting("immediate", lead=0),
    Setting("two_steps", lead=2),
    Setting("low_cost", ratio=2),
    Setting("high_cost", ratio=8),
    Setting("clipped", feedback="clipped"),
    Setting("censored", feedback="fulfilled"),
    Setting("calendar"),
)


def limits(panel, stage, cfg):
    left, right = panel.period(stage)
    history = panel.x[:, left - 8 : left]
    opening = np.repeat(
        np.rint(history.mean(axis=1)).astype(np.int64)[:, None], cfg.lead, axis=1
    )
    # Capacity is external to the simulated store. In every run use the same recorded past.
    caps = np.array(
        [int(panel.x[:, i - 4 : i].sum()) * cfg.percent // 400 for i in range(left, right)],
        dtype=np.int64,
    )
    return opening, caps


@dataclass
class Ledger:
    order: np.ndarray
    received: np.ndarray
    filled: np.ndarray
    end: np.ndarray
    plans: list
    choices: list

    @staticmethod
    def new(n, periods, opening):
        arrays = [np.zeros((n, periods), dtype=np.int64) for _ in range(4)]
        arrays[1][:, : opening.shape[1]] = opening
        return Ledger(*arrays, [None] * periods, [None] * periods)

    def verify(self, d, opening, caps, lead):
        expected = np.hstack([opening, self.order])[:, : d.shape[1]]
        if not np.array_equal(self.received, expected):
            raise ArithmeticError("Receipt lag")
        if np.any((self.order < 0)) or np.any(self.order.sum(axis=0) > caps):
            raise ArithmeticError("Order limit")
        if lead and np.any(self.order[:, -lead:]):
            raise ArithmeticError("Late order")
        stock = self.received + np.column_stack(
            [np.zeros(len(d), dtype=np.int64), self.end[:, :-1]]
        )
        if not np.array_equal(self.filled, np.minimum(stock, d)) or not np.array_equal(
            self.end, stock - self.filled
        ):
            raise ArithmeticError("Flow conservation")


def run(
    panel: Panel, stage: str, cfg=Setting(), names=None, predictor: Callable = targets
) -> dict[str, Ledger]:
    """Run each policy on its own stock and history, sharing only observed inputs."""
    start, stop = panel.period(stage)
    L, T = cfg.lead, stop - start
    if T <= L or start < 24 + L:
        raise ValueError("Insufficient horizon or history")
    opening, caps = limits(panel, stage, cfg)
    x = panel.x
    initial = x[:, :start]
    ledgers = {}
    if names is None:
        names = (
            list(predictor(initial, L, cfg.ratio)) + list(DIRECT) + list(CARRY) + ["adaptive"]
        )
    if len(names) != len(set(names)) or not names:
        raise ValueError("Expected unique policy names")
    need_targets = any(k not in SPECIAL for k in names)
    for key in names:
        ledgers[key] = Ledger.new(len(x), T, opening)
    tracker = Tracker(opening, panel.groups, cfg.ratio) if "adaptive" in names else None
    for t in range(T):
        history = x[:, : start + t]
        if cfg.feedback == "clipped":
            history = np.minimum(history, panel.clip)
        common = {}
        can_order = t + L < T
        if can_order and need_targets and cfg.feedback != "fulfilled":
            common = predictor(history, L, cfg.ratio)
        for key, book in ledgers.items():
            before = book.received[:, t] + (book.end[:, t - 1] if t else 0)
            if can_order:
                features = history
                if cfg.feedback == "fulfilled":
                    features = np.hstack([initial, book.filled[:, :t]])
                pipe = book.received[:, t + 1 : t + L]
                if key in CARRY:
                    q = carry_order(features, before, pipe, caps[t], L, cfg.ratio, CARRY[key])
                elif key in DIRECT:
                    plan = dispatch(
                        features,
                        before,
                        pipe,
                        panel.groups,
                        caps[t],
                        L,
                        cfg.ratio,
                        *DIRECT[key],
                    )
                    book.plans[t] = plan
                    q = plan.order
                else:
                    fitted = common if common else predictor(features, L, cfg.ratio)
                    position = before + pipe.sum(axis=1)
                    if key == "adaptive":
                        desired, book.choices[t] = tracker.decide(fitted, caps[t])
                    else:
                        desired = fitted[key]
                    if (
                        desired.shape != position.shape
                        or desired.dtype.kind not in "iu"
                        or desired.min() < 0
                    ):
                        raise ValueError("Invalid stock-position forecast")
                    q = apportion(np.maximum(desired - position, 0), caps[t])
                book.order[:, t] = q
                book.received[:, t + L] = q
                if L == 0:
                    before = before + q
            book.filled[:, t] = np.minimum(before, x[:, start + t])
            book.end[:, t] = before - book.filled[:, t]
            if key == "adaptive" and can_order:
                signal = book.filled[:, t] if cfg.feedback == "fulfilled" else x[:, start + t]
                if cfg.feedback == "clipped":
                    signal = np.minimum(signal, panel.clip)
                tracker.close(signal)
    for book in ledgers.values():
        book.verify(x[:, start:stop], opening, caps, L)
    return ledgers


def divide(num, den):
    return float(num) / den if den else None


def group_results(panel, stage, cfg, key, book):
    left, right = panel.period(stage)
    demand = panel.x[:, left:right]
    for g, name in enumerate((*GROUPS, "all")):
        idx = panel.groups == g if g < len(GROUPS) else slice(None)
        requested = demand[idx].sum(axis=1)
        filled = book.filled[idx].sum(axis=1)
        lost = requested - filled
        active = requested > 0
        loss, held = int(lost.sum()), int(book.end[idx].sum())
        yield dict(
            panel=panel.name,
            stage=stage,
            scenario=cfg.label,
            method=key,
            group=name,
            items=len(filled),
            active=int(active.sum()),
            zero_service=int(np.sum(active & (filled == 0))),
            units=int(requested.sum()),
            served=int(filled.sum()),
            lost=loss,
            holding=held,
            orders=int(book.order[idx].sum()),
            ending=int(book.end[idx, -1].sum()),
            cost=held + cfg.ratio * loss,
            fill=divide(int(filled.sum()), int(requested.sum())),
            macro_fill=(
                float(np.mean(filled[active] / requested[active])) if np.any(active) else None
            ),
        )


def summary(panel, stage, cfg, key, book):
    rows = list(group_results(panel, stage, cfg, key, book))
    policies = {r["group"] + "_fill": r["fill"] for r in rows[:-1]}
    final = {k: v for k, v in rows[-1].items() if k != "group"}
    _, caps = limits(panel, stage, cfg)
    plans = [p for p in book.plans if p is not None]
    return dict(
        **final,
        **policies,
        capacity=int(caps[: len(caps) - cfg.lead].sum()),
        relaxed=sum(p.applied < p.target for p in plans),
        cap_hits=int(
            np.sum(
                (book.order.sum(axis=0) == caps)
                & (caps > 0)
                & (np.arange(len(caps)) < len(caps) - cfg.lead)
            )
        ),
    )


def select(rows):
    """Use one UK prefix only. Choose a comparator, cost policy and conditional alternative."""
    if not rows or any(
        (r["panel"], r["stage"], r["scenario"]) != ("uk", "development", "main") for r in rows
    ):
        raise ValueError("Require UK development scores")

    def best(subset):
        return min(subset, key=lambda r: (r["cost"], r["method"]))["method"]

    feasible = [r for r in rows if r["slow_fill"] is not None and r["slow_fill"] >= 0.50]
    observed = [r for r in rows if r["slow_fill"] is not None]
    fallback = (
        min(observed, key=lambda r: (-r["slow_fill"], r["cost"], r["method"]))["method"]
        if observed
        else best(rows)
    )
    service = best(feasible) if feasible else fallback
    high = [r for r in rows if r["slow_fill"] is not None and r["slow_fill"] >= 0.70]
    return dict(
        stretch=best(high) if high else service,
        stretch_feasible=bool(high),
        simple=best([r for r in rows if r["method"] in SIMPLE]),
        cost=best(rows),
        service=service,
        service_feasible=bool(feasible),
    )
