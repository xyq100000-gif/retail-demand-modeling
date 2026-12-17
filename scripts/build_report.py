"""Prepare the English decision memo as print-ready HTML. Use A4 and background colours."""

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
mark = """<svg xmlns="http://www.w3.org/2000/svg" width="26" height="26" viewBox="0 0 36 36">
<rect width="36" height="36" rx="10" fill="#0a4940"/><path d="M7 25V17H12V25ZM15.5 25V13H20.5V25ZM24 25V9H29V25Z" fill="#bff1cd"/>
<path d="M7 28H29" stroke="#65bd98" stroke-width="1.5"/></svg>"""


def read(name):
    return pd.read_csv(REPORTS / (name + ".csv"))


def table(labels, rows, highlight=None, classes=""):
    body = ""
    for i, row in enumerate(rows):
        body += (
            ('<tr class="pick">' if i == highlight else "<tr>")
            + "".join(f"<td>{x}</td>" for x in row)
            + "</tr>"
        )
    return (
        f'<table class="{classes}"><thead><tr>'
        + "".join(f"<th>{v}</th>" for v in labels.split("|"))
        + "</tr></thead><tbody>"
        + body
        + "</tbody></table>"
    )


def page(num, head, body, source):
    return f"""<article><header><strong>{mark}Retail Demand Lab</strong><span>{head}　 / 　17 DEC 2026</span></header>
        <main>{body}</main><footer><span>{source}</span><b>0{num} / 05</b></footer></article>"""


def weekly_chart():
    w = (
        read("public/capacity_weeks")
        .query("percent==100")
        .pivot(index="week", columns="method", values="loss")
    )
    g = w.proportional - w.poisson
    assert len(g) == 12 and g.sum() == 828 and (g > 0).sum() == 9
    chart = [
        '<svg viewBox="0 0 664 169" role="img" aria-label="Pro rata loss minus shared capacity loss each week, positive for W40 through W48 and negative in the last three weeks">',
        '<line x1="3" y1="68" x2="661" y2="68" stroke="#b1c2bd"/>',
    ]
    for i, (week, v) in enumerate(g.items()):
        x = 29 + i * 55
        c = "#007767" if v > 0 else "#b55424"
        height = abs(v) * 0.165
        y = 68 - height if v > 0 else 68
        text_y = y - 6 if v > 0 else y + height + 14
        chart.append(f'<rect x="{x-15}" y="{y}" width="30" height="{height}" rx="2.5" fill="{c}"/>')
        label = f"{v:+d}".replace("-", "−")
        chart.append(
            f'<text x="{x}" y="{text_y}" font-weight="600" font-size="12.5" fill="{c}" text-anchor="middle">{label}</text>'
        )
        chart.append(
            f'<text x="{x}" y="162" fill="#405d63" text-anchor="middle" font-size="12.5">W{week}</text>'
        )
    return "".join(chart) + "</svg>"


def one():
    return page(
        1,
        "Decision brief",
        f"""
    <div class="tag">Retail analytics　 /　 Forecasting and operations research</div>
    <h1 class="top">What should a retailer stock<br>when space is limited?</h1>
    <p class="lead">Test the order rule at the same capacity before recommending it. In a simulation for 811 products, faster sellers gained slots, while shortages for slow sellers rose from 575 to 969 units.</p>
    <div class="grid">
      <section class="blue"><div class="pretitle skip">01　/　No shared limit</div><div class="num">8.03%</div>
        <h3>Lower simulated loss</h3>
        <p>Against a specified 12-week empirical quantile, loss fell from 38,739 to 35,629. The new rule requested 4,718 more units across 12 weeks.</p></section>
      <section class="call"><div class="pretitle">02　/　Same weekly limit</div><div class="num">1.88%</div>
        <h3>Lower loss at equal volume</h3>
        <p>With 81,810 slots in total, allocating by expected benefit instead of cutting orders proportionally reduced both shortage and excess by 207 units.</p></section>
    </div>
    <p class="small part"><b>Different comparisons.</b> Both use recorded purchases as a proxy for requirements and assign three loss units to every unit short and one to every unit left over. Neither percentage measures cash savings. Other equally valid empirical quantiles cut the first advantage to 3.75–3.95%.</p>
    <h2>With a shared limit, the last three weeks reversed course</h2>
    <div class="keyline"><b>Weekly loss avoided versus proportional cuts</b><span><span class="hit">+ lower loss</span>　 /　 <span class="miss">− higher loss</span></span></div>
    <figure>{weekly_chart()}<figcaption>Each weekly limit equals the preceding four weeks’ average volume rounded down. The first nine weeks saved 1,332 simulated points. The final three gave back 504, leaving an 828-point improvement.</figcaption></figure>
    <div class="grid part">
      <section><h3>What to test next</h3><p>Run a shadow plan using real unit sizes and stock on hand. Agree service requirements for slow sellers before allowing volume to shift toward faster sellers.</p></section>
      <section><h3>Why use a second dataset?</h3><p>The original store extract contains positive sales only. Its missing weeks cannot support an inventory simulation. A public weekly matrix includes explicit zeros.</p></section>
    </div>
    <p class="ref">AI-assisted historical simulation. No live orders. Public benchmark from Tan (2014), <a href="https://doi.org/10.24432/C5XS4Q">Sales Transactions Weekly</a>, UCI, <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. The separate store study starts on page 4.</p>
    """,
        "Public benchmark　 ·　 9,732 product-week decisions　 ·　 W40–W51",
    )


def two():
    s = read("public/summary")
    methods = s.pivot(index="ratio", columns="policy", values="loss")
    rows = []
    for k, r in methods.iterrows():
        rows.append(
            [
                f"{k} to 1",
                f"{k/(k+1):.1%}",
                f"{r.emp12:,}",
                f"{r.boost_blend:,}",
                f"{1-r.boost_blend/r.emp12:.2%}",
                f"{int(r.rank()['boost_blend'])} / 15",
            ]
        )
    cost = table("Short / excess|Target|Empirical|Selected|Reduction|Rank", rows, 2, "tight")
    return page(
        2,
        "Public study",
        f"""
    <div class="tag">01　 /　 The one-week decision</div>
    <h1>From purchases to an integer order</h1>
    <p class="lead">The forecast gives a mean. The order quantity also reflects the relative cost of shortages and excess stock.</p>
    <div class="steps"><div><b>W0–W27</b>Initial histories</div><div><b>W28–W39</b>Select one rule</div><div><b>W40–W51</b>Evaluate weekly</div><div><b>W52</b>Plan only</div></div>
    <div class="grid">
    <section><h3>Forecast before the week begins</h3>
      <p>SQL windows stop at the previous week. A pooled Poisson boosting model uses lagged volume, rolling means, zero counts, a second moment and earlier average purchases. No full-year derived features enter.</p></section>
    <section><h3>Choose the smallest optimal count</h3>
      <p>Blend 60% of the tree forecast with 40% of a 12-week product mean scaled by the recent portfolio trend. Use the smallest integer whose fitted Poisson cumulative probability reaches k / (k + 1).</p></section>
    </div>
    <div class="call part"><div class="eq">Loss(Q, Y) = k × max(Y − Q, 0) + max(Q − Y, 0)</div>
    <p class="small">At k = 3 the decision targets the 75th percentile. For 1,957 fewer units short and 2,761 more left over, the loss change is 3 × (−1,957) + 2,761 = <b>−3,110</b>.</p></div>
    <h2>Does the result depend on the cost assumption?</h2>
    {cost}
    <p class="ref">The empirical comparator is the smallest qualifying order statistic from the previous 12 purchases. Each rule recomputes quantities at each ratio. Only the 3-to-1 scenario was used for selection.</p>
    <h2>The strongest challenge is the baseline itself</h2>
    <p>At 75%, any integer between the ninth and tenth sorted purchases minimises empirical loss. Those values differ on 4,369 decisions. Using the rounded midpoint or the upper end reduces the advantage to <b>3.75% or 3.95%</b>. All three comparisons favour the selected policy in each of the 12 weeks.</p>
    <div class="grid part">
    <section class="soft"><h3>Selection stayed fixed</h3><p>The blend won development at 32,611. On evaluation, the calibrated tree (35,519) and plain tree (35,571) both beat it. Excluding W51 from scoring would put the blend first.</p></section>
    <section class="soft"><h3>Totals hide individual misses</h3><p>Across products, 477 improved, 174 tied and 160 worsened. The mean forecast was 2.30% low in aggregate. Orders covered 77.86% of purchases by row, falling to 72.49% on high-volume rows.</p></section>
    </div>
    """,
        "Public study　 ·　 reports/public/summary.csv, weekly.csv, tie_checks.csv",
    )


def three():
    f = read("public/capacity_bands")
    rows = []
    for pct in (90, 100, 110):
        t = f[f.percent == pct].groupby("method").sum(numeric_only=True)
        pro, greedy, within = [t.loc[m] for m in ["proportional", "poisson", "within_band"]]
        rows.append(
            [
                f"{pct}%",
                f"{greedy.planned:,.0f}",
                f"{pro.loss:,.0f}",
                f"{greedy.loss:,.0f}",
                f"{1-greedy.loss/pro.loss:.2%}",
                f"{within.loss:,.0f}",
            ]
        )
    capacity = table("Limit|Total units|Pro rata|Shared|Reduction|Within band", rows, 1)
    b = f[f.percent == 100].set_index(["band", "method"])
    rows = []
    for k, label in zip(
        ("low", "middle", "high"),
        ("Low  ·  below 1", "Mid  ·  1 to &lt; 10", "High  ·  10 or more"),
    ):
        a = b.loc[(k, "poisson")]
        r = b.loc[(k, "proportional")]

        def diff(x):
            return f"{x:+,.0f}".replace("-", "−")

        rows.append(
            [
                label,
                diff(a.planned - r.planned),
                f"{r.short:,.0f}",
                f"{a.short:,.0f}",
                diff(a.excess - r.excess),
                diff(a.loss - r.loss),
            ]
        )
    rows.append(["All rows", "0", "11,402", "11,195", "−207", "−828"])
    split = table(
        "Units per week|Δ slots|Short before|Short after|Δ excess|Δ loss", rows, 3, "tight"
    )
    return page(
        3,
        "Allocation study",
        f"""
    <div class="tag">02　 /　 Exploratory capacity test</div>
    <h1>Keep total space fixed. Change the mix.</h1>
    <p class="lead">With one slot per unit and a fixed forecast, which product gets the next slot?</p>
    <div class="blue">
       <div class="pretitle skip">Expected benefit of unit j for product i</div>
       <div class="eq">Δᵢ(j) = k − (k + 1) × Fᵢ(j − 1)</div>
       <p style="font-size:10pt;margin-top:1.8mm">Unit j avoids k points if purchased and costs one otherwise. Its expected benefit falls or stays flat as j rises. Taking the largest positive benefits first is optimal under a single equal-size limit.</p>
    </div>
    <h2>At each limit, compare three ways to ration stock</h2>
    <p>Pro rata scales orders with largest-remainder rounding. The shared rule pools all products. The third rule optimises within each volume band, retaining its pro rata total.</p>
    <div class="part">{capacity}</div>
    <p class="ref">Loss at 3 to 1. Limits scale the trailing four-week mean. Reduction compares shared with pro rata.</p>
    <h2>Who benefits from the 100% allocation?</h2>
    {split}
    <p class="ref">Bands use a rolling 12-week product mean. Changes are shared minus pro rata. Lower loss is better.</p>
    <div class="grid part">
     <section><h3>Where the forecast was optimistic</h3><p>The model expected loss to fall from 36,543 to 34,856, or 4.62%. Replay showed 1.88%. Both loss levels were underestimated.</p></section>
     <section><h3>What the extra constraint did</h3><p>Fixing group totals raised loss by 52 points at the main limit. It also did slightly worse at both other limits. Individual products can still lose slots.</p></section>
    </div>
    <div class="amber part"><b>Decision.</b> Test the shared rule in shadow mode if total loss is the objective. A minimum range promise requires product-level service targets and availability data.</div>
    <p class="ref">Capacity was tested after evaluation. The allocation shift prompted the additional band constraint.</p>
    """,
        "Public study　 ·　 reports/public/capacity.csv, capacity_bands.csv",
    )


def four():
    s = read("sample/summary").query("period=='later'").set_index("model")
    rows = []
    for k, label in [
        ("H0", "Store–item mean"),
        ("H9", "Pooled NB2"),
        ("M4", "Additive Poisson"),
        ("P9", "Varying slopes"),
        ("P1", "Pooled Poisson"),
    ]:
        r = s.loc[k]
        rows.append(
            [
                k,
                label,
                f"{r.mean_rmse:.3f}",
                f"{r.mean_mae:.3f}",
                f"{r.pooled_wape:.2%}",
                f"{r.pooled_bias:+.2%}".replace("-", "−"),
            ]
        )
    metrics = table("Model|Specification|RMSE|MAE|WAPE|Bias", rows, 3, "textcol tight")
    return page(
        4,
        "Store study",
        f"""
    <div class="tag">03　 /　 Retrospective analysis of a separate sales sample</div>
    <h1>What did the analyst know at the time?</h1>
    <p class="lead">The starting point was a store-level analysis of frozen pizza. Its 9,996 weekly observations cover 77 stores, 12 products and 156 weeks. Every recorded count is positive.</p>
    <div class="trio">
    <section class="soft"><div class="num sm">8.82%</div><p>Only 878 of 9,952 eligible rows have the same pair recorded one week earlier.</p></section>
    <section class="soft"><div class="num sm">8 weeks</div><p>Median gap between two observations of the same store and product.</p></section>
    <section class="soft"><div class="num sm">101,274</div><p>Additional positive rows for these products appear in a same-source archive.</p></section>
    </div>
    <p class="part">All 9,996 store, product and week keys match the archive. For each, recorded spend divided by units agrees with the price. This cannot establish whether the price was known at the forecast origin. The estimand is recorded units on supplied rows, conditional on inclusion.</p>
    <h2>Keep two information sets separate</h2>
    <div class="grid">
    <section><h3>History only　 /　 H0 and H9</h3>
     <p>Given a store, product and week, estimate from past records. H0 uses a pair mean with product and overall fallbacks. H9 shrinks pair effects and models seasonality with a negative binomial likelihood.</p></section>
    <section><h3>Same-week inputs　 /　 M4, P9 and P1</h3>
     <p>Also supply regular price, observed discount and promotion indicators. P9 uses a negative binomial model with product-specific responses. Advance availability remains unverified.</p></section>
    </div>
    <h2>Later windows　 /　 2,471 scored observations</h2>
    {metrics}
    <p class="ref">Train through weeks 96, 108 and 120. Predict the next 12 weeks as a batch. RMSE and MAE are means of window scores. WAPE and signed bias divide pooled absolute and signed errors by total observed units. Positive bias means overprediction.</p>
    <div class="call part"><b>Keep the simple history rule.</b> H9 increased average RMSE by 0.63%. With contemporaneous inputs, P9 reduced M4’s RMSE by 4.67% and won all three windows. P1 scored better still on average, but replacing P9 after evaluation would overstate the selection evidence.</div>
    <p class="ref">The earlier five-window analysis and final 24 weeks had already been inspected. The later windows are internal replays. None provides independent evidence of future performance at another retailer.</p>
    """,
        "Store study　 ·　 reports/sample/comparison.csv, summary.csv and panel_audit.json",
    )


def five():
    d = read("archive/history_depth").set_index(["period", "model"])
    metrics = []
    for period, coverage, weeks in [
        ("W97-132", "8 → 96", "32 / 36"),
        ("W133-156", "10 → 129", "23 / 24"),
    ]:
        a = d.loc[(period, "A")]
        b = d.loc[(period, "B")]
        metrics.append(
            [
                period.replace("-", "–"),
                coverage,
                f"{a.rmse:.3f}",
                f"{b.rmse:.3f}",
                f"{1-b.rmse/a.rmse:.2%}",
                weeks,
            ]
        )
    comp = table("Weeks|Prior rows¹|Sample|Richer history|RMSE drop|Weeks won", metrics, 1)
    return page(
        5,
        "Evidence and limits",
        f"""
    <div class="tag">04　 /　 What to collect before investing in a new model</div>
    <h1>More history helped a simple estimator</h1>
    <p class="lead">Two archive checks address different questions. The first changes the rows being scored. The second changes the history available for the same original queries.</p>
    <h2>01　 /　 Score additional rows without refitting on them</h2>
    <p>Fit on the original sample through week 132. On 16,763 complete, additional positive records in weeks 133–156, conditional RMSE was 6.810 for M4 and 6.385 for P9. The original 1,649-row replay gave 6.753 and 6.386. The additional rows share the same calendar and source.</p>
    <div class="soft part"><b>Which error matters?</b> In the sample replay, P1 had lower RMSE than P9 (6.254 versus 6.386), but its total bias was −10.55% versus −4.69%. P9’s promotional rows produced 63.90% of squared error on 25.29% of rows, while WAPE was lower than on regular rows (35.28% versus 38.61%).</div>
    <h2>02　 /　 Hold the original queries fixed</h2>
    <p>Rebuild H0 with all positive records for these products up to each origin. Include observed units even when price is missing. Never append the sample a second time. No later archive sales enter training.</p>
    <div class="part">{comp}</div>
    <p class="ref">¹ Median earlier observations per queried pair, sample → archive. RMSE pools all rows here. The 12-week-window means on page 4 give equal weight to each window. These two summaries need not coincide.</p>
    <p class="part">In the final replay, the 150 queries with at most four sample history rows saw the largest RMSE decline, 20.42%. The mix of recorded observations also changed. The exercise cannot measure the causal value of collecting another record.</p>
    <h2>What makes the analysis checkable?</h2>
    <div class="grid">
     <section><h3>Time and numerical checks</h3><p>Rolling selection compared 34 store models. Separate R fits reproduced the earlier six specifications. A second optimiser agreed on 24 H9 and P9 error statistics to within 0.000001.</p></section>
     <section><h3>Public replication</h3><p>Independent matrix calculations reproduced the weekly ordering scores. Replacing current and later observations at three origins left all 15 rules unchanged. Tiny allocations were also checked by exhaustive search.</p></section>
    </div>
    <p class="ref"><b>Evidence.</b> Public data from <a href="https://archive.ics.uci.edu/dataset/396/sales+transactions+dataset+weekly">UCI 396</a> under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Only product codes and weekly counts were kept and sorted. Store evidence uses a private extract matched to a <a href="https://github.com/sanyamjain15/Breakfast-At-The-Frat/tree/c9277636425ee791700ddbd3c219d69f174bdd48/dunnhumby_Breakfast-at-the-Frat">third-party snapshot</a> of <a href="https://www.dunnhumby.com/source-files/">dunnhumby data</a>. Only aggregate results are supplied. Methods draw on <a href="https://otexts.com/fpp3/regression.html">forecast information sets</a> and the <a href="https://ocw.mit.edu/courses/15-760b-introduction-to-operations-management-spring-2004/a6608e17a8ec8957ab797240629d9d6a_lec6_invntry.pdf#page=20">single-period inventory model</a>.</p>
    """,
        "Store study　 ·　 reports/archive/history_depth.csv and coverage_check.csv",
    )


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--out", type=Path, default=ROOT / "runs/Case_Study.html")
    args = cmd.parse_args()
    css = (ROOT / "scripts/report.css").read_text(encoding="utf8")
    html = (
        """<!doctype html><html lang="en"><head><meta charset="utf-8">
    <title>Retail Demand Lab | Forecasts and allocation under a weekly limit</title>
    <style>"""
        + css
        + "</style></head><body>"
        + one()
        + two()
        + three()
        + four()
        + five()
        + "</body></html>"
    )
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(html, encoding="utf8", newline="\n")
    print("Prepared", args.out.name)


if __name__ == "__main__":
    main()
