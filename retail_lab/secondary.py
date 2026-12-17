"""Secondary analysis. Compare alternate shrinkage and additional keys, not new epochs."""

from pathlib import Path

import numpy as np
import pandas as pd

from .data import FIELDS, KEY, FLAGS, panel
from .evaluation import save_json, save_table, scoring_rows, evaluate
from .models import MODELS, predict
from .peer import fit_predict
from .provenance import verify
from .history_depth import write_history_depth


def peer_rows(train, test):
    rev = {v: k for k, v in FIELDS.items()}
    tr = train.rename(columns=rev)
    te = test.drop(columns="units").rename(columns=rev)
    output = []
    for tag, plan, cap in [("RH", False, False), ("RP", True, True), ("RU", True, False)]:
        x = te if plan else te[["STORE_NUM", "UPC", "MANUFACTURER", "week"]]
        q = fit_predict(tr, x, plan=plan, week_col="week", cap_override=cap)
        output.append(
            test[["units", "week", "promo"]].assign(
                origin=int(train.week.max()),
                horizon=int(test.week.nunique()),
                track="conditional" if plan else "history",
                model=tag,
                fitted=q,
            )
        )
    return pd.concat(output, ignore_index=True)


def check_support(train, test):
    flags = ["item", *FLAGS]
    ranges = train.groupby(flags).discount.agg(["min", "max"]).reset_index()
    future = test.merge(ranges, on=flags, how="left", validate="many_to_one")
    ok = future.discount.between(future["min"] - 1e-9, future["max"] + 1e-9)
    mask = ok & future.promo.eq(1)
    stress = []
    for amount in (-0.05, 0, 0.05):
        x = future[MODELS["P9"].inputs].copy()
        revised = (x.discount + amount).clip(lower=future["min"], upper=future["max"])
        x.loc[mask, "discount"] = revised[mask]
        x["price"] = x.base * (1 - x.discount)
        q = predict(train, x, "P9")
        err = q - future.units.to_numpy()
        stress.append(
            dict(
                change=amount,
                eligible=int(mask.sum()),
                affected=int((abs(future.discount - x.discount) > 1e-9).sum()),
                mean_prediction=q.mean(),
                rmse=np.sqrt(np.mean(err**2)),
                bias=err.sum() / future.units.sum(),
            )
        )
    return dict(
        rows=len(test),
        without_discount_support=int((~ok).sum()),
        regular_rows=len(train[train.promo == 0]),
        regular_markdowns=int(((train.promo == 0) & (abs(train.discount) > 1e-9)).sum()),
        criterion="Same item and flag pattern with a discount in the historical min/max range",
        bounded_stress=stress,
    )


def peer_study(df, out):
    pieces = []
    for end in [48, 60, 72, 84, 96, 108, 120, 132]:
        tr = df[df.week <= end]
        te = df[df.week.between(end + 1, end + (12 if end != 132 else 24))]
        pieces.append(evaluate(peer_rows(tr, te)))
    save_table(out / "peer.csv", pd.concat(pieces, ignore_index=True))
    save_json(out / "pricing_support.json", check_support(tr, te))


def archive_study(path, workbook, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    info, source = verify(path, workbook)
    course = panel(path)
    archive = source[list(FIELDS)].dropna().rename(columns=FIELDS)
    for k in ["store", "item"]:
        archive[k] = archive[k].astype("int64").astype(str)
    archive["week"] = ((archive.stamp - course.stamp.min()) / 7 + 1).astype(int)
    archive["promo"] = archive[FLAGS].max(axis=1).astype(int)
    archive["discount"] = 1 - archive.price / archive.base
    eligible = archive[archive.week.between(133, 156)].merge(
        course[KEY], on=KEY, how="left", indicator=True, validate="one_to_one"
    )
    test = eligible[eligible._merge == "left_only"].drop(columns="_merge")
    train = course[course.week <= 132]
    if len(test) != info["complete_omitted_by_split"]["133-156"]:
        raise ValueError("Archive split mismatch")
    # No training step above or below draws rows from the supplemental table.
    a = scoring_rows(train, test, ["H0", "H1", "H9", "M4", "P9", "P1"])
    b = peer_rows(train, test)
    check = evaluate(pd.concat([a, b], ignore_index=True))
    info["archive_test_rows"] = len(test)
    info["archive_test_unknown_stores"] = int((~test.store.isin(train.store)).sum())
    info["archive_test_unknown_items"] = int((~test["item"].isin(train["item"])).sum())
    save_json(out / "provenance.json", info)
    save_table(out / "coverage_check.csv", check)
    # Exploratory, distinct estimand. Never use the withheld archive evaluation units.
    write_history_depth(course, source, out)
