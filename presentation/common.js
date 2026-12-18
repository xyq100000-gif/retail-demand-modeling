let cn = false;
const $ = (id) => document.getElementById(id);
const T = (en, zh) => (cn ? zh : en);
const fmt = (x, d = 2) =>
  Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (x, d = 2) => fmt(100 * x, d) + "%";
const signed = (x, d = 2) => (Number(x) > 0 ? "+" : "") + fmt(x, d);
const sum = (a) => a.reduce((x, y) => x + +y, 0);
const mean = (a) => sum(a) / a.length;
const median = (a) => {
  const s = [...a].sort((a, b) => a - b);
  return (s[Math.floor((s.length - 1) / 2)] + s[Math.floor(s.length / 2)]) / 2;
};
const take = (rows, key) => rows.map((r) => +r[key]);
const E = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const intro = (k, title, desc) =>
  '<div class="lead"><div class="eyebrow">' +
  k +
  "</div><h1>" +
  title +
  "</h1><p>" +
  desc +
  "</p></div>";
const stat = (label, value, small = "", cls = "") =>
  '<div class="stat ' +
  cls +
  '"><span>' +
  label +
  "</span><b>" +
  value +
  "</b><small>" +
  small +
  "</small></div>";
const stats = (...blocks) => '<div class="stats">' + blocks.join("") + "</div>";
const note = (s) => '<div class="note">' + s + "</div>";
const cap = (s) => '<div class="caption">' + s + "</div>";
const mini = (label, x, f, color = "var(--accent)") =>
  '<div class="minirow"><span>' +
  label +
  '</span><div class="track"><i style="background:' +
  color +
  ";width:" +
  Math.max(0, Math.min(100, 100 * x)) +
  '%"></i></div><b>' +
  f +
  "</b></div>";
const panel = (s, cls = "") => '<section class="panel ' + cls + '">' + s + "</section>";
const layout = (s, t, cls = "") => '<div class="layout ' + cls + '">' + s + t + "</div>";
const tools = (...a) => '<div class="tools">' + a.join("") + "</div>";
const heading = (s, t = "") => '<div class="spread"><h2>' + s + "</h2>" + t + "</div>";
const tip = (s) => '<div class="tip">' + s + "</div>";
const divider = '<div class="hrule"></div>';
function table(head, rows, highlight = -1) {
  return (
    '<div class="scroller" tabindex="0"><table><thead><tr>' +
    head.map((x) => '<th scope="col">' + x + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r, i) =>
          "<tr" +
          ((Array.isArray(highlight) ? highlight.includes(i) : i === highlight)
            ? ' class="selected"'
            : "") +
          ">" +
          r.map((v) => "<td>" + v + "</td>").join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}
function options(key, label, items) {
  return (
    '<div class="field"><div class="labeltext">' +
    label +
    '</div><div class="options" role="group" aria-label="' +
    E(label) +
    '">' +
    items
      .map(
        ([v, l]) =>
          '<button data-key="' +
          key +
          '" data-val="' +
          E(v) +
          '" aria-pressed="' +
          (String(state[key]) === String(v)) +
          '">' +
          l +
          "</button>",
      )
      .join("") +
    "</div></div>"
  );
}
function menu(key, label, items) {
  return (
    '<label class="field"><span class="labeltext">' +
    label +
    '</span><select data-key="' +
    key +
    '">' +
    items
      .map(
        ([v, l]) =>
          '<option value="' +
          E(v) +
          '" ' +
          (String(state[key]) === String(v) ? "selected" : "") +
          ">" +
          l +
          "</option>",
      )
      .join("") +
    "</select></label>"
  );
}
function exportLink() {
  return (
    '<button type="button" class="exp" id="export"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/></svg>' +
    T("Export CSV", "导出 CSV") +
    "</button>"
  );
}
function download(name, contents, mime = "text/csv;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([contents], { type: mime }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
let downloadRows = [];
function exportRows() {
  const fields = Object.keys(downloadRows[0]);
  function cell(x) {
    return '"' + String(x ?? "").replaceAll('"', '""') + '"';
  }
  download(
    "study-" + state.page + ".csv",
    "\ufeff" +
      [fields, ...downloadRows.map((r) => fields.map((k) => r[k]))]
        .map((row) => row.map(cell).join(","))
        .join("\r\n") +
      "\r\n",
  );
}
function legend(series) {
  return (
    '<div class="legend">' +
    series
      .map((s) => '<span><i style="background:' + s.color + '"></i>' + s.label + "</span>")
      .join("") +
    "</div>"
  );
}
function trend(title, labels, series, lo, hi, format, focus = -1, nticks = 4, points = true) {
  const w = innerWidth < 550 ? 340 : 625,
    h = innerWidth < 550 ? 238 : 250,
    left = w === 340 ? 48 : 60,
    right = 18,
    top = 17,
    bottom = 34;
  const X = (i) => left + ((w - left - right) * i) / Math.max(1, labels.length - 1),
    Y = (y) => top + ((h - top - bottom) * (hi - y)) / (hi - lo);
  let g =
    '<svg class="chart" role="img" aria-label="' + E(title) + '" viewBox="0 0 ' + w + " " + h + '">';
  for (let j = 0; j <= nticks; j++) {
    const v = lo + ((hi - lo) * j) / nticks;
    g +=
      '<line x1="' +
      left +
      '" y1="' +
      Y(v) +
      '" x2="' +
      (w - right) +
      '" y2="' +
      Y(v) +
      '" stroke="var(--line)"/><text text-anchor="end" x="' +
      (left - 8) +
      '" y="' +
      (Y(v) + 4) +
      '" fill="var(--soft)" font-size="12">' +
      format(v) +
      "</text>";
  }
  if (focus >= 0)
    g +=
      '<line x1="' +
      X(focus) +
      '" y1="' +
      top +
      '" x2="' +
      X(focus) +
      '" y2="' +
      (h - bottom) +
      '" stroke="var(--muted)" stroke-dasharray="4 3"/>';
  labels.forEach((label, i) => {
    if (label !== null)
      g +=
        '<text x="' +
        X(i) +
        '" y="' +
        (h - 10) +
        '" font-size="12" text-anchor="middle" fill="var(--soft)">' +
        label +
        "</text>";
  });
  for (const s of series) {
    let line = "",
      dots = "",
      fresh = true;
    s.values.forEach((v, i) => {
      if (v === null) {
        fresh = true;
        return;
      }
      line += (fresh ? "M" : "L") + X(i) + " " + Y(v) + " ";
      fresh = false;
      if ((points && !s.dash) || i === focus)
        dots +=
          '<circle cx="' +
          X(i) +
          '" cy="' +
          Y(v) +
          '" r="' +
          (i === focus ? 5 : 3.4) +
          '" stroke="white" fill="' +
          s.color +
          '" stroke-width="1.6"/>';
    });
    g +=
      '<path d="' +
      line +
      '" stroke="' +
      s.color +
      '" stroke-width="' +
      (s.dash ? 1.75 : 2.55) +
      '" ' +
      (s.dash ? 'stroke-dasharray="6 5"' : "") +
      ' fill="none" stroke-linejoin="round"/>' +
      dots;
  }
  return "<figure>" + g + "</svg>" + legend(series) + "</figure>";
}
function refresh() {
  document.documentElement.lang = T("en", "zh-CN");
  $("brand").textContent = brand();
  $("meta").textContent = subtitle();
  $("lang").textContent = T("中文", "English");
  const names = tabs();
  $("nav").innerHTML = names
    .map(
      ([k, l], i) =>
        '<button data-page="' +
        k +
        '" ' +
        (k === state.page ? 'aria-current="page"' : "") +
        "><span>0" +
        (i + 1) +
        "</span>" +
        l +
        "</button>",
    )
    .join("");
  $("nav").setAttribute("aria-label", T("Study views", "研究视图"));
  $("foot").innerHTML =
    "<span>" +
    footer() +
    "</span><span>" +
    T("Offline · No uploads", "离线运行 · 无需上传") +
    "</span>";
  downloadRows = [];
  $("content").innerHTML = page();
  if ($("export")) $("export").onclick = exportRows;
  if (typeof enhance === "function") enhance();
}
function update(key, value) {
  const active = document.activeElement,
    saved = active?.dataset;
  state[key] = typeof state[key] === "number" ? Number(value) : value;
  if (typeof adjust === "function") adjust(key);
  refresh();
  if (saved && saved.key) {
    const selector =
      '[data-key="' +
      saved.key +
      '"]' +
      (saved.val !== undefined ? '[data-val="' + saved.val + '"]' : "");
    document.querySelector(selector)?.focus({ preventScroll: true });
  }
}
function boot() {
  function setpage() {
    const id = location.hash.substring(1);
    state.page = tabs().some((a) => a[0] === id) ? id : tabs()[0][0];
    refresh();
  }
  $("lang").onclick = () => {
    cn = !cn;
    refresh();
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.page) {
      location.hash = b.dataset.page;
      return;
    }
    if (b.dataset.key) update(b.dataset.key, b.dataset.val);
  });
  document.addEventListener("change", (e) => {
    if (e.target.matches("select[data-key]")) update(e.target.dataset.key, e.target.value);
  });
  window.addEventListener("hashchange", () => {
    setpage();
    window.scrollTo(0, 0);
    document.querySelector("nav [aria-current]")?.focus({ preventScroll: true });
  });
  let narrow = window.innerWidth < 550;
  window.addEventListener("resize", () => {
    if (narrow !== window.innerWidth < 550) {
      narrow = !narrow;
      refresh();
    }
  });
  setpage();
}
