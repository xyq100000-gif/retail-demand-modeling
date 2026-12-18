const state = {
  page: "catalogue",
  region: "uk",
  budget: "original",
  cataloguePolicy: "pooled",
  market: "uk",
  method: "pooled",
  base: "emp12",
  measure: "fill",
  tier: "slow",
  rule: "floor70",
  stress: "uk",
  stressMethod: "pooled",
  quantity: D.capacity,
  goal: 70,
  penalty: 4,
};
const brand = () => T("Replenishment lab", "零售补货实验室");
const subtitle = () => T("Recorded sales  /  simulated inventory", "历史销量  /  库存模拟");
const tabs = () => [
  ["catalogue", T("Assortment", "商品目录")],
  ["compare", T("Policy choice", "策略选择")],
  ["transfer", T("Other markets", "跨市场检验")],
  ["service", T("Service targets", "服务目标")],
  ["stress", T("Stress tests", "压力测试")],
  ["order", T("Next order", "下一张订单")],
];
const footer = () =>
  T(
    "Source  ·  UCI Online Retail II and Sales Transactions Dataset Weekly. Recorded sales proxy requests. All inventory states, order limits and penalties are assumptions.",
    "来源为 UCI 的 Online Retail II 和 Sales Transactions Dataset Weekly。以实际记录的销量代理需求，库存、订货上限和惩罚均为模拟设定。",
  );
const navy = "var(--dark)",
  sea = "var(--accent)",
  gold = "var(--alt)";
const num = (n) => fmt(n, 0);
const delta = (x) => signed(x * 100, 2) + "%";
const pp = (x) => signed(100 * x, 2) + T(" pp", " 个百分点");
const row = (k, v) => '<div class="charge"><span>' + k + "</span><b>" + v + "</b></div>";
const markets = () => [
  ["uk", T("UK", "英国")],
  ["export", T("Outside UK", "非英国")],
  ["weekly", T("811 products", "811 种商品")],
];
const tierNames = () => [
  ["slow", T("Slow", "慢销")],
  ["middle", T("Middle", "中频")],
  ["regular", T("Regular", "常销")],
];
const marketControl = () => options("market", T("Evaluation sample", "评估样本"), markets());
const names = (key) =>
  ({
    pooled: T("Pooled forecast", "分组分位数法"),
    season_trim: T("Trimmed seasonal", "季节修剪"),
    adaptive: T("Adaptive switch", "动态切换"),
    emp12: T("12-window empirical", "12 窗口经验法"),
    emp26: T("26-window empirical", "26 窗口经验法"),
    tsb: T("TSB", "TSB"),
    tsb75: T("TSB × 0.75", "TSB × 0.75"),
    mean4: T("4-week mean", "4 周均值"),
    mean24: T("24-week mean", "24 周均值"),
    season_tsb: T("Seasonal TSB", "季节 TSB"),
    poisson: T("Poisson", "泊松"),
    nb12: T("Negative binomial", "负二项"),
    lost_sales: T("Lost sales correction", "缺货修正"),
    path12: T("12 paths", "12 条历史路径"),
    path24: T("24 paths", "24 条历史路径"),
  })[key] ||
  (key.startsWith("floor")
    ? T("Floor ", "目标 ") + key.slice(5) + "%"
    : T("FIFO +", "先进先出 +") + key.slice(5));
function tag(k) {
  return '<span title="' + E(k) + '">' + names(k) + "</span>";
}
const mainSet = (p) => D.summary.filter((r) => r.panel === p && r.scenario === "main");
const get = (p, m, k = "main") =>
  D.summary.find((r) => r.panel === p && r.method === m && r.scenario === k);
const methods = () => mainSet("uk").map((r) => r.method);
const menuOf = (key, title, keys) =>
  menu(
    key,
    title,
    keys.map((k) => [k, names(k)]),
  );
const methodChoice = () => menuOf("method", T("Policy", "补货策略"), methods());
const baseChoice = () =>
  menuOf("base", T("Compare with", "对照策略"), [...new Set(D.pairs.map((p) => p.baseline))]);
const timeTicks = (a) =>
  a.map((v, i) =>
    i === a.length - 1 || (i % Math.ceil((a.length - 1) / 5) === 0 && i < a.length - 2)
      ? "W" + v
      : null,
  );
function points(x) {
  return num(x) + T(" points", " 分");
}
function drawSeries(rows, index, key) {
  return rows.map((x) => (key === "fill" ? x[4] / x[3] : x[index] / 1000));
}
function compare() {
  const { market: p, method: m, base: b, measure: field } = state;
  const a = get(p, m),
    r = get(p, b);
  const weekly = (k) => D.weeks.filter((x) => x[0] === p && x[1] === k);
  const x = weekly(m),
    y = weekly(b),
    pair = D.pairs.find((z) => z.panel === p && z.method === m && z.baseline === b);
  const costChange = (a.cost - r.cost) / r.cost;
  const info =
    p === "uk"
      ? T(
          "4,013 products · 26 evaluation weeks · UK customers",
          "4,013 种商品 · 26 个评估周 · 英国顾客",
        )
      : p === "export"
        ? T(
            "2,865 products · 26 evaluation weeks · Same merchant",
            "2,865 种商品 · 26 个评估周 · 同一商家",
          )
        : T(
            "811 products · 12 evaluation weeks · Separate panel",
            "811 种商品 · 12 个评估周 · 另一份数据",
          );
  const series = [
    { label: names(m), color: sea, values: drawSeries(x, 6, field) },
    { label: names(b), color: gold, values: drawSeries(y, 6, field), dash: true },
  ];
  const hi = field === "fill" ? 1 : Math.ceil(Math.max(...series.flatMap((x) => x.values)) / 4) * 4;
  const f = field === "fill" ? (v) => pct(v, 0) : (v) => fmt(v, 0) + "k";
  const graph = trend(
    T("Weekly outcomes", "逐周指标"),
    timeTicks(x.map((r) => r[2])),
    series,
    0,
    hi,
    f,
  );
  const paid = 4 * (a.lost - r.lost),
    carry = a.holding - r.holding;
  const comp = pair
    ? T("Lower cost in ", "成本更低的周数为 ") +
      pair.wins +
      " / " +
      x.length +
      T(
        " weeks. Omit one week and the cost reduction ranges from ",
        "。依次去掉一周，成本降幅区间为 ",
      ) +
      delta(pair.omit_min) +
      " — " +
      delta(pair.omit_max) +
      T(". Stock paths stay fixed.", "。沿用原库存路径。")
    : T("The two selections coincide.", "所选方案与对照相同。");
  downloadRows = x.map((v, i) => ({
    panel: p,
    week: v[2],
    policy: m,
    comparison: b,
    units: v[3],
    served: v[4],
    comparison_served: y[i][4],
    holding: v[5],
    cost: v[6],
    comparison_cost: y[i][6],
    orders: v[7],
    arrivals: v[8],
    capacity: v[9],
  }));
  const ranked = mainSet(p).sort((a, b) => a.cost - b.cost);
  return (
    intro(
      info,
      T("What changes when you change the order?", "换一种补货策略，谁能买到货？"),
      T(
        "Replay recorded units with a one-week lead. Each missed unit costs four points. Each unit left at the end of a week costs one. Lower cost can come at the expense of service.",
        "按周回放历史销量，提前一周订货。少满足一件计 4 分，每周末多存一件计 1 分。成本越低越好，也要看有多少需求没被满足。",
      ),
    ) +
    tools(marketControl(), methodChoice(), baseChoice(), exportLink()) +
    stats(
      stat(
        T("Cost change", "成本变化"),
        delta(costChange),
        points(a.cost),
        costChange > 0 ? "bad" : "accent",
      ),
      stat(
        T("Unit fill", "需求满足率"),
        pct(a.fill),
        pp(a.fill - r.fill),
        a.fill < r.fill ? "bad" : "accent",
      ),
      stat(T("Slow-item fill", "慢销品满足率"), pct(a.slow_fill), pp(a.slow_fill - r.slow_fill)),
      stat(
        T("Active items never served", "有需求却从未售出的商品"),
        num(a.zero_service),
        T("Out of ", "有需求的商品共 ") + num(a.active),
      ),
    ) +
    layout(
      panel(
        heading(
          T("Along the replay", "每周回放"),
          options("measure", T("Weekly metric", "逐周指标"), [
            ["fill", T("Fill", "满足率")],
            ["cost", T("Cost", "成本")],
          ]),
        ) +
          graph +
          cap(comp),
      ),
      panel(
        heading(T("Where the points went", "成本从哪里来")) +
          cap(names(m) + "  −  " + names(b)) +
          row(T("Shortage penalty", "缺货惩罚"), signed(paid, 0)) +
          row(T("Holding cost", "持有成本"), signed(carry, 0)) +
          divider +
          row(T("Total difference", "总变化"), signed(a.cost - r.cost, 0)) +
          "<blockquote>" +
          T("A change of ", "相对对照，少满足件数变化 ") +
          signed(a.lost - r.lost, 0) +
          T(" missed units and ", "，库存件周变化 ") +
          signed(carry, 0) +
          T(" unit-weeks of stock.", "。") +
          "</blockquote>",
        "shade",
      ),
    ) +
    panel(
      heading(T("All 23 policies", "全部 23 种策略")) +
        cap(
          T(
            "Sorted after evaluation. UK development chose Trimmed seasonal for cost, Pooled forecast for the stricter service screen, and Adaptive switch as the two-panel compromise.",
            "按评估成本事后排序。原开发阶段以成本选出季节修剪法，以更严格的服务要求选出分组分位数法，两个开发面板的折中策略为动态切换。",
          ),
        ) +
        '<div class="scrollbox">' +
        table(
          [
            T("Policy", "策略"),
            T("Cost", "成本"),
            T("Fill", "满足率"),
            T("Slow", "慢销"),
            T("By item¹", "商品均值¹"),
            T("Missed units", "未满足件数"),
            T("Ending stock", "期末库存"),
          ],
          ranked.map((z) => [
            tag(z.method),
            num(z.cost),
            pct(z.fill),
            pct(z.slow_fill),
            pct(z.macro_fill),
            num(z.lost),
            num(z.ending),
          ]),
          ranked.findIndex((z) => z.method === m),
        ) +
        "</div>" +
        cap(
          T(
            "¹ Each active product has the same weight. TSB updates demand occurrence and size separately. Hover over a policy name for its CSV identifier.",
            "¹ 有需求的商品等权。TSB 分别更新需求是否发生和数量。悬停在策略名上可查看结果表代码。",
          ),
        ),
    )
  );
}

function transfer() {
  const { method: m, base: b } = state;
  const cases = markets().map(([p, title]) => {
    const a = get(p, m),
      r = get(p, b);
    return {
      market: p,
      title,
      policy: m,
      comparator: b,
      cost_change: (a.cost - r.cost) / r.cost,
      fill_change: a.fill - r.fill,
      slow_change: a.slow_fill - r.slow_fill,
      more_unserved: a.zero_service - r.zero_service,
      meets_all: a.cost <= r.cost && a.fill >= r.fill && a.slow_fill >= r.slow_fill,
    };
  });
  downloadRows = cases.map(({ title, ...data }) => data);
  const rows = cases.map((z) => [
    z.title,
    delta(z.cost_change),
    pp(z.fill_change),
    pp(z.slow_change),
    signed(z.more_unserved, 0),
  ]);
  return (
    intro(
      T("Transfer  /  same rules and thresholds", "迁移检验  /  不重选策略或阈值"),
      T("Will the same decision travel?", "换一批顾客，结论还成立吗？"),
      T(
        "Require no higher cost, no lower overall fill and no lower slow-item fill. Test each region separately. Changing the policies here is exploratory.",
        "同时要求成本不增加、总满足率和慢销满足率均不下降。每个地区单独判断。切换方案后的对照属于探索性分析。",
      ),
    ) +
    tools(methodChoice(), baseChoice(), exportLink()) +
    '<div class="grid3">' +
    cases
      .map((z) =>
        panel(
          heading(z.title) +
            row(T("Cost", "成本"), delta(z.cost_change)) +
            row(T("Fill", "满足率"), pp(z.fill_change)) +
            row(T("Slow items", "慢销品"), pp(z.slow_change)) +
            divider +
            '<h3 class="' +
            (z.meets_all ? "good" : "bad") +
            '">' +
            (z.meets_all
              ? T("All three conditions met", "三项均满足")
              : T("Falls short", "未同时达标")) +
            "</h3>",
        ),
      )
      .join("") +
    "</div>" +
    '<div class="rh"></div>' +
    panel(
      heading(names(m) + "  −  " + names(b)) +
        table(
          [
            T("Sample", "样本"),
            T("Cost change", "成本变化"),
            T("Fill", "满足率"),
            T("Slow", "慢销"),
            T("Extra items never served", "新增零服务商品数"),
          ],
          rows,
        ) +
        cap(
          T(
            "Fill changes are in percentage points. A product counts as never served only when it has positive recorded units in that evaluation window.",
            "满足率的差以百分点表示。零服务商品仅计入评估期有记录需求的品种。",
          ),
        ),
    ) +
    layout(
      panel(
        heading(T("Original question", "事先确定的问题")) +
          "<p>" +
          T(
            "Pooled forecast passed all three comparisons against the 12-window benchmark on the UK panel. Outside the UK, cost rose 2.00% even though both fill measures improved. The adaptive rule also lost on cost to the trimmed seasonal, 24-week mean and TSB policies there.",
            "英国分组分位数法相较 12 窗口经验法通过了三项检验。非英国样本两项满足率均有改善，成本却上升了 2.00%。当地动态切换法在成本上也输给了季节修剪、24 周均值和 TSB。",
          ) +
          "</p>",
      ),
      panel(
        heading(T("What the split can establish", "检验边界")) +
          "<p>" +
          T(
            "The regional follow-up shares a merchant, dates and 2,854 product codes with the UK panel. The 811-product panel comes from a different source and appeared in earlier research. None is a live pilot.",
            "区域检验与英国样本来自同一个商家、同一时段，共享 2,854 个商品编号。另一个 811 商品面板来自不同来源且在早期研究里用过。三者都是历史回放。",
          ) +
          "</p>",
      ),
      "equal",
    )
  );
}
function service() {
  const { market: p, rule: m, tier: g } = state;
  const a = D.service.filter((r) => r[0] === p && r[1] === m && r[2] === g);
  const s = (i) => sum(a.map((r) => r[i]));
  const proj = s(7) / s(6),
    actual = s(9) / s(8);
  const hist = a.map((r) => ({
    market: p,
    rule: m,
    group: g,
    arrival: r[3],
    target: r[4],
    applied: r[5],
    predicted: r[6] ? r[7] / r[6] : null,
    served: r[9],
    recorded: r[8],
    actual: r[8] ? r[9] / r[8] : null,
  }));
  const n = hist.filter((x) => x.recorded && x.served * 100 < x.recorded * x.target).length;
  downloadRows = hist;
  const series = [
    { label: T("Projected", "模型预计"), values: hist.map((v) => v.predicted), color: sea },
    { label: T("Realised", "模拟实际"), values: hist.map((v) => v.actual), color: gold },
    {
      label: T("Feasible floor", "可行下限"),
      values: hist.map((v) => v.applied / 100),
      color: navy,
      dash: true,
    },
  ];
  return (
    intro(
      T("One-week delivery  /  arrival weeks only", "提前一周订货  /  仅计订单可影响的到货周"),
      T("A feasible plan can still miss its target", "计划可行，服务仍可能失约"),
      T(
        "Each decision uses 24 recent paths to estimate demand on arrival. The allocator enforces a common projected floor for three groups and lowers it if capacity binds. Compare with what was actually served in the replay.",
        "每次下单时用最近 24 条历史路径估计到货周需求。三个组共享一个预测满足率下限，容量不够时逐步调低。再对照历史回放实际满足了多少。",
      ),
    ) +
    tools(
      marketControl(),
      options("tier", T("Group", "商品分组"), tierNames()),
      options(
        "rule",
        T("Requested floor", "申请下限"),
        [40, 55, 70, 85].map((t) => ["floor" + t, t + "%"]),
      ),
      exportLink(),
    ) +
    stats(
      stat(T("Plan", "模型预计"), pct(proj), T("Across scenario units", "按预测件数汇总")),
      stat(T("Replay", "回放结果"), pct(actual), pp(actual - proj), actual < proj ? "bad" : "accent"),
      stat(
        T("Below target", "未达目标"),
        n + " / " + hist.filter((r) => r.recorded).length,
        T("Active arrival weeks", "有需求的到货周"),
      ),
      stat(
        T("Floor reduced", "下调下限"),
        hist.filter((r) => r.applied < r.target).length,
        T("Orders across the whole range", "按全目录订单计"),
      ),
    ) +
    layout(
      panel(
        heading(T("Service on arrival", "到货周满足率")) +
          trend("Service", timeTicks(hist.map((x) => x.arrival)), series, 0, 1, (v) => pct(v, 0)) +
          cap(
            T(
              "The initial receipt was committed in advance. It is omitted here and included in the policy totals.",
              "首周到货量预先承诺，本页不计入；策略比较页保留。",
            ),
          ),
      ),
      panel(
        heading(T("Read the gap", "理解落差")) +
          "<p>" +
          T(
            "A floor restricts the order under the historical scenarios. Large orders, long idle spells and changes in product mix can break that forecast. Even a perfect optimiser cannot make an incomplete set of scenarios representative.",
            "下限只约束历史情景里的订单。突发大单、长时间不销售和品类变化会造成预测偏差。即使优化求解完全正确，历史情景也未必代表未来。",
          ) +
          "</p>" +
          note(
            T(
              "Slow items had recorded units in at most a quarter of initial calendar weeks. Regular items were active in at least three quarters. Groups are fixed before evaluation.",
              "初始日历周里有销售记录的周数不超过四分之一为慢销，至少四分之三为常销。分组在评估前确定。",
            ),
          ),
      ),
    ) +
    panel(
      heading(T("Arrival ledger", "到货记录")) +
        table(
          [
            T("Week", "周"),
            T("Target", "目标"),
            T("Applied", "采用"),
            T("Plan", "预计"),
            T("Units", "记录件数"),
            T("Filled", "满足件数"),
            T("Replay", "回放"),
          ],
          hist.map((v) => [
            "W" + v.arrival,
            v.target + "%",
            v.applied + "%",
            v.predicted === null ? "—" : pct(v.predicted),
            num(v.recorded),
            num(v.served),
            v.actual === null ? "—" : pct(v.actual),
          ]),
          hist.flatMap((v, i) => (v.applied < v.target ? [i] : [])),
        ),
    )
  );
}

const ruleName = (k) =>
  ({
    frozen: T("Frozen", "固定名单"),
    once: T("One refresh", "更新一次"),
    rolling: T("Rolling", "滚动纳入"),
    protected: T("Protect originals", "老品优先"),
  })[k];
function catalogue() {
  const { region: p, budget: budget, cataloguePolicy: m } = state;
  const rec = D.ranges.filter((r) => r.panel === p && r.budget === budget && r.method === m);
  downloadRows = rec;
  const [old, once, rolling, guard] = rec;
  const pick = guard || rolling;
  const change = pick.cost / old.cost - 1;
  const labels = [
    T("First-year lines", "首年商品"),
    T("Entered in development", "开发期出现"),
    T("Entered in evaluation", "评估期出现"),
  ];
  const colors = [sea, "#5886b0", gold];
  const bars = rec
    .map((r) => {
      const v = [r.original_served, r.development_served, r.recent_served];
      return (
        '<div class="rangebar"><div class="charge"><span>' +
        ruleName(r.rule) +
        "</span><b>" +
        pct(r.fill) +
        '</b></div><div class="meter" role="img" aria-label="' +
        E(ruleName(r.rule) + " " + pct(r.fill)) +
        '">' +
        v
          .map(
            (a, i) => '<i style="width:' + (100 * a) / r.units + "%;background:" + colors[i] + '"></i>',
          )
          .join("") +
        "</div></div>"
      );
    })
    .join("");
  const guardNote = guard
    ? T(
        "Give first-year products their original orders. Offer only spare capacity to newer lines. Every first-year order, receipt, sale and closing balance matches the frozen catalogue, item by item.",
        "先完整保留老商品原先的订货决策，再把剩余容量分给新增商品。所有老商品的订单、到货、成交和结存均与固定方案逐周一致。",
      )
    : T(
        "Admit a product only after its first observed week. With a one-week lead, its first possible receipt is two weeks after it appears.",
        "每种商品首次被观察到一周后才可下单。再加一周提前期，最早到货时间为首次出现的两周后。",
      );
  const main = panel(
    heading(T("Which requests get filled?", "哪些需求得到满足？")) +
      cap(
        T(
          "Share of all recorded units served, by first appearance. The light remainder is unserved.",
          "按商品首次出现时间拆分，浅灰部分为未满足的需求。",
        ),
      ) +
      bars +
      legend(labels.map((label, i) => ({ label, color: colors[i] }))),
  );
  const side = panel(
    heading(ruleName(pick.rule)) +
      cap(T("Relative to a frozen product list", "与固定名单相比")) +
      row(T("Additional units served", "额外满足件数"), signed(pick.served - old.served, 0)) +
      row(
        T("First-year units served Δ", "原有商品满足件数变化"),
        signed(pick.original_served - old.original_served, 0),
      ) +
      row(T("Simulated cost Δ", "模拟成本变化"), delta(change)) +
      divider +
      '<p class="small">' +
      guardNote +
      "</p>",
    "shade",
  );
  return (
    intro(
      T(
        "UCI Online Retail II   /   June – December 2011   /   26 weeks",
        "UCI Online Retail II   /   2011 年 6 月至 12 月   /   26 周",
      ),
      T("Can new products fit the same order limit?", "同样的订货上限，能多服务多少新品需求？"),
      T(
        "Hold the forecasting rule, opening stock and order limits fixed. Change which products may be replenished. Recorded sales stand in for requests. Stock, delivery and cost are simulated.",
        "固定预测规则、起始库存和每周订货上限，只改变哪些商品可以补货。用真实销售记录代理需求，库存、到货和成本均为模拟。",
      ),
    ) +
    tools(
      options("region", T("Customers", "顾客地区"), markets().slice(0, 2)),
      menuOf("cataloguePolicy", T("Forecast", "预测方法"), ["pooled", "emp12", "mean4", "season_trim"]),
      options("budget", T("Limit based on sales of", "订货上限参考范围"), [
        ["original", T("Originals", "原商品")],
        ["expanded", T("All lines", "全部商品")],
      ]),
      exportLink(),
    ) +
    stats(
      stat(
        T("Recorded units", "记录件数"),
        num(old.units),
        num(old.active) + T(" active products", " 种有需求的商品"),
      ),
      stat(
        T("First-year coverage", "首年名单覆盖率"),
        pct(old.original_units / old.units),
        T("Share of units in scope", "按评估期记录件数"),
      ),
      stat(
        T("Frozen list fill", "固定名单满足率"),
        pct(old.fill),
        num(old.zero_service) + T(" items never served", " 种商品零服务"),
      ),
      stat(
        guard ? T("Protected fill", "保护方案满足率") : T("Rolling fill", "滚动方案满足率"),
        pct(pick.fill),
        pp(pick.fill - old.fill),
        "accent",
      ),
    ) +
    layout(main, side) +
    panel(
      heading(T("The cost of changing the range", "更新名单的代价")) +
        table(
          [
            T("Rule", "名单"),
            T("Served", "满足件数"),
            T("Originals Δ", "原商品变化"),
            T("Never served", "零服务品种"),
            T("Order units", "订货件数"),
            T("Stock × weeks", "库存件周"),
            T("Cost", "成本分数"),
          ],
          rec.map((r) => [
            ruleName(r.rule),
            num(r.served),
            signed(r.original_served - old.original_served, 0),
            num(r.zero_service),
            num(r.orders),
            num(r.holding),
            num(r.cost),
          ]),
          rec.length - 1,
        ) +
        cap(
          T(
            "Cost = 4 × missed units + weekly closing stocks. One refresh admits all products seen before evaluation. Rolling adds new lines after first observation. Only the original-limit pooled experiment tests the protected rule.",
            "成本分数 = 4 × 未满足件数 + 每周末库存之和。更新一次纳入评估前已知的全部商品，滚动方案继续纳入已观察到的新品。老品优先只在原上限、分组分位数法下检验。",
          ),
        ) +
        note(
          T(
            "This follow-up was prompted by the fixed-list results. It assumes an external record of requests even for products never stocked. The other tabs compare the original fixed lists only.",
            "这是看到固定名单结果后设计的延伸实验。它假设即使没备货也有外部记录可观察需求。其他页只比较原来的固定名单。",
          ),
        ),
    )
  );
}
const stressName = (k) =>
  ({
    main: T("Main", "主要设定"),
    tight: T("85% capacity", "85% 容量"),
    loose: T("115% capacity", "115% 容量"),
    immediate: T("Same week", "当周到货"),
    two_steps: T("Two weeks", "两周后到货"),
    low_cost: T("Loss × 2", "缺货 × 2"),
    high_cost: T("Loss × 8", "缺货 × 8"),
    clipped: T("Clipped history", "历史截尾"),
    censored: T("Only sales observed", "仅见已满足量"),
    calendar: T("Empty weeks kept", "保留全空周"),
  })[k];
function stress() {
  const p = state.stress,
    m = state.stressMethod,
    avail = D.summary.filter((r) => r.panel === p && r.scenario === "tight").map((x) => x.method);
  const source = D.summary.filter((r) => r.panel === p && r.method === m);
  const rec = source.map((r) => {
    const a = get(p, "emp12", r.scenario);
    return {
      panel: p,
      policy: m,
      scenario: r.scenario,
      cost: r.cost,
      baseline_cost: a.cost,
      change: r.cost / a.cost - 1,
      fill: r.fill,
      fill_change: r.fill - a.fill,
      perfect: r.perfect_cost,
    };
  });
  downloadRows = rec;
  const info = rec.find((r) => r.scenario === "main"),
    limited = rec.find((r) => r.scenario === "censored");
  return (
    intro(
      T("Sensitivity  /  matched baselines", "敏感性分析  /  同口径对照"),
      T("Which assumption matters?", "哪条假设会改变结论？"),
      T(
        "Re-run each policy against the 12-window empirical benchmark under identical conditions. The perfect-information lower bound sees every future order request.",
        "每个情景下都与相同条件的 12 窗口经验法比较。完全信息下界假设可以提前知道全部未来需求。",
      ),
    ) +
    tools(
      options(
        "stress",
        T("Evaluation sample", "评估样本"),
        markets().filter((x) => x[0] !== "export"),
      ),
      menuOf("stressMethod", T("Policy", "策略"), avail),
      exportLink(),
    ) +
    stats(
      stat(T("Main fill", "主要设定满足率"), pct(info.fill), names(m)),
      stat(T("Sales-only feedback", "仅反馈成交量"), pct(limited.fill), pp(limited.fill - info.fill)),
      stat(
        T("Perfect-information cost", "完全信息成本"),
        num(info.perfect),
        T("Main scenario", "主要设定"),
      ),
      stat(
        T("Cost above the bound", "超过下界的成本"),
        num(info.cost - info.perfect),
        T("Points in main scenario", "主要设定分数"),
      ),
    ) +
    panel(
      heading(T("Compare within each row", "在同一行内比较")) +
        table(
          [
            T("Assumption", "假设"),
            T("Cost", "成本"),
            T("Benchmark", "对照成本"),
            T("Cost change", "成本变化"),
            T("Fill", "满足率"),
            T("Fill change", "满足率变化"),
            T("Lower bound", "理论下界"),
          ],
          rec.map((x) => [
            stressName(x.scenario),
            num(x.cost),
            num(x.baseline_cost),
            delta(x.change),
            pct(x.fill),
            pp(x.fill_change),
            num(x.perfect),
          ]),
          rec.findIndex((x) => x.scenario === "censored"),
        ) +
        cap(
          T(
            "Baseline penalties are four points per miss and one per unit-week held. A cost difference across different penalty scales has no direct economic meaning.",
            "主要设定缺货每件 4 分，持有每件每周 1 分。惩罚系数不同的两行，成本分数不可直接比较。",
          ),
        ),
    ) +
    layout(
      panel(
        heading(T("Feedback can hide demand", "成交量可能掩盖缺货")) +
          "<p>" +
          T(
            "Under sales-only feedback, future forecasts see only their own fulfilled units during evaluation. The external capacity schedule and the scoring demand remain unchanged.",
            "仅成交反馈下，评估期间预测只能看到自身已满足量。外部订货容量和评分需求继续使用相同的记录。",
          ) +
          "</p>",
      ),
      panel(
        heading(T("A diagnostic bound", "下界的意义")) +
          "<p>" +
          T(
            "A fully informed planner chooses the timing and destination of every possible unit. Its advantage includes knowledge of the future and the freedom to drop service goals. The gap cannot be claimed as achievable savings.",
            "完全信息优化器能事先调度每一件商品，还能放弃服务约束。相差的分数不能当作可兑现的节省金额。",
          ) +
          "</p>",
      ),
      "equal",
    )
  );
}

// Positive needs are sorted. Each incremental block hits exactly h of 24 paths.
function solve(cap, target, ratio) {
  const m = 24,
    n = D.codes.length;
  const demand = [0, 0, 0],
    base = [0, 0, 0],
    supply = Array.from({ length: 3 }, () => Array(m + 1).fill(0));
  const blocks = Array.from({ length: m + 1 }, () => []);
  D.codes.forEach((r, i) => {
    const [code, g, stock, d, x] = r;
    demand[g] += d;
    base[g] += d - sum(x);
    x.forEach((v, j) => {
      const u = v - (x[j - 1] || 0),
        h = x.length - j;
      if (u) {
        blocks[h].push({ i, g, u });
        supply[g][h] += u;
      }
    });
  });
  const required = (goal) =>
    demand.map((v, g) => {
      let shortage = Math.ceil((v * goal) / 100) - base[g],
        units = 0;
      for (let h = m; h > 0 && shortage > 0; --h) {
        const k = Math.min(supply[g][h], Math.ceil(shortage / h));
        shortage -= k * h;
        units += k;
      }
      if (shortage > 0) throw Error("Incomplete path allocation");
      return units;
    });
  let floor = target,
    minima = required(floor);
  while (sum(minima) > cap && floor > 0) minima = required(--floor);
  let q = Array(n).fill(0),
    covered = base.slice();
  function take(h, amount, g) {
    const a = blocks[h].filter((b) => b.u > 0 && (g < 0 || b.g === g));
    const units = sum(a.map((b) => b.u));
    if (!units || !amount) return 0;
    const want = Math.min(amount, units);
    let extra = want;
    for (const b of a) {
      b.take = Math.floor((b.u * want) / units);
      extra -= b.take;
      b.rem = (b.u * want) % units;
    }
    if (extra) {
      a.sort((u, v) => v.rem - u.rem || u.i - v.i);
      for (let j = 0; j < extra; ++j) a[j].take++;
    }
    for (const b of a) {
      q[b.i] += b.take;
      b.u -= b.take;
      covered[b.g] += h * b.take;
    }
    return want;
  }
  minima.forEach((v, g) => {
    let rem = v;
    for (let h = m; h > 0 && rem > 0; --h) rem -= take(h, rem, g);
    if (rem) throw Error("Unfilled floor");
  });
  const min = sum(minima);
  let left = cap - min;
  for (let h = m; (ratio + 1) * h > m && left > 0; --h) left -= take(h, left, -1);
  if (covered.some((v, g) => 100 * v < floor * demand[g]) || sum(q) > cap)
    throw Error("Infeasible plan");
  return { q, floor, min, ordered: sum(q), demand, covered };
}
function nextRows(plan) {
  return D.codes.map(([product, g, available, d, x], i) => ({
    product,
    group: ["slow", "middle", "regular"][g],
    available,
    order: plan.q[i],
    expected_request: d / 24,
    expected_filled: (d - sum(x.map((v) => Math.max(0, v - plan.q[i])))) / 24,
  }));
}
function rowTable(rows, filter = "") {
  const a = rows
    .filter((r) => r.product.toUpperCase().includes(filter.trim().toUpperCase()))
    .sort((a, b) => b.order - a.order)
    .slice(0, 15);
  if (!a.length) return note(T("No matching product.", "没有找到匹配商品。"));
  return table(
    [
      T("Product", "代码"),
      T("Group", "组别"),
      T("On hand", "库存"),
      T("Order", "下单"),
      T("Expected units", "预计需求"),
      T("Expected filled", "预计满足"),
    ],
    a.map((v) => [
      E(v.product),
      tierNames().find((z) => z[0] === v.group)[1],
      num(v.available),
      num(v.order),
      fmt(v.expected_request),
      fmt(v.expected_filled),
    ]),
  );
}
function slider(key, label, max) {
  return (
    '<label class="field"><span class="labeltext">' +
    label +
    '<output id="v' +
    key +
    '">' +
    num(state[key]) +
    '</output></span><input type="range" id="' +
    key +
    '" min="0" max="' +
    max +
    '" value="' +
    state[key] +
    '" step="1"></label>'
  );
}
function order() {
  const { quantity, goal, penalty } = state;
  const plan = solve(quantity, goal, penalty);
  downloadRows = nextRows(plan);
  const physical = quantity ? plan.ordered / quantity : 0;
  const expected = plan.covered.map((v, i) => v / plan.demand[i]);
  return (
    intro(
      T("Illustration  /  UK  /  no future outcomes", "示例  /  英国  /  无未来实绩"),
      T("Decide what to order next", "下一周怎么下单？"),
      T(
        "Use the final recorded history of the 4,013 original UK products. Start with illustrative stock equal to each item’s rounded eight-week mean. Orders arrive in one week. Export the complete proposal locally.",
        "使用英国首年名单 4,013 种商品的末期历史。期初库存假设为各商品过去 8 周销量均值取整，下单一周后到货。完整建议可在本地导出。",
      ),
    ) +
    tools(
      slider("quantity", T("Order limit", "订货上限"), 2 * D.capacity),
      slider("goal", T("Requested floor %", "申请下限 %"), 100),
      options(
        "penalty",
        T("Cost per miss", "缺货惩罚"),
        [2, 4, 8].map((v) => [v, v]),
      ),
      exportLink(),
    ) +
    '<div class="chips">' +
    [0, Math.floor(D.capacity / 2), D.capacity, 2 * D.capacity]
      .map(
        (v, i) =>
          '<button data-key="quantity" data-val="' +
          v +
          '">' +
          [
            T("No capacity", "零容量"),
            T("Half", "减半"),
            T("Historical mean", "历史均值"),
            T("Double", "加倍"),
          ][i] +
          " · " +
          num(v) +
          "</button>",
      )
      .join("") +
    "</div>" +
    stats(
      stat(
        T("Feasible floor", "可行下限"),
        plan.floor + "%",
        T("Requested ", "申请 ") + goal + "%",
        plan.floor < goal ? "bad" : "accent",
      ),
      stat(T("Required for floor", "达到下限至少需要"), num(plan.min), T("Order units", "件")),
      stat(
        T("Order units", "建议订货"),
        num(plan.ordered),
        pct(physical, 1) + T(" of limit", " 的容量"),
        "accent",
      ),
      stat(
        T("Unused limit", "剩余容量"),
        num(quantity - plan.ordered),
        T("No forced purchases", "无需用尽上限"),
      ),
    ) +
    layout(
      panel(
        heading(T("Expected arrival fill", "预计到货周满足率")) +
          tierNames()
            .map((v, i) => mini(v[1], expected[i], pct(expected[i]), i === 0 ? gold : sea))
            .join("") +
          cap(
            T(
              "Projected from the last 24 overlapping two-week paths. Each ratio uses total projected units.",
              "按最近 24 条相互重叠的两周历史路径，汇总预测件数计算。",
            ),
          ),
      ),
      panel(
        heading(T("Allocation rule", "配给规则")) +
          "<p>" +
          T(
            "Secure the largest feasible whole percentage up to the request. Spend spare capacity while an extra unit reduces projected arrival cost. Historical scenarios can overstate service.",
            "先达到不超过申请值的最大可行整数百分比。剩余容量只在增订一件能降低预期到货成本时使用。历史情景可能高估满足率。",
          ) +
          "</p>",
      ),
    ) +
    panel(
      heading(
        T("15 largest matching orders", "匹配结果中订货量最高的 15 种"),
        '<input id="find" type="search" autocomplete="off" aria-label="' +
          T("Search product code", "查商品代码") +
          '" placeholder="' +
          T("Search product…", "查商品代码…") +
          '">',
      ) +
        '<div id="list">' +
        rowTable(downloadRows) +
        "</div>" +
        cap(
          T(
            "The CSV includes all 4,013 products. This calculation uses the 24-path allocation rule, separate from the assortment comparison.",
            "导出文件包括全部 4,013 种商品。本页使用 24 路径配给，与目录对照实验分开。",
          ),
        ),
    )
  );
}
function enhance() {
  for (const key of ["quantity", "goal"]) {
    if (!$(key)) continue;
    $(key).oninput = (e) => {
      $("v" + key).value = num(e.target.value);
    };
    $(key).onchange = (e) => {
      update(key, +e.target.value);
      $(key).focus({ preventScroll: true });
    };
  }
  if ($("find"))
    $("find").oninput = (e) => {
      $("list").innerHTML = rowTable(downloadRows, e.target.value);
    };
}
function page() {
  return { catalogue, compare, transfer, service, stress, order }[state.page]();
}
