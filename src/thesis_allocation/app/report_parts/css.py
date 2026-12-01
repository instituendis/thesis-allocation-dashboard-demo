_CSS = """
:root { --ink:#1d2433; --muted:#5b6475; --line:#d9dde5; --accent:#2f5d8a;
        --good:#2f7d4f; --warn:#a86a00; --bad:#b3261e; --soft:#f4f6fa; }
* { box-sizing: border-box; }
body { font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
       color: var(--ink); margin: 0 auto; max-width: 1100px; padding: 24px;
       font-size: 13px; line-height: 1.45; background: #fff; }
h1 { color: var(--accent); font-size: 22px; margin: 0 0 2px; }
h2 { color: var(--accent); font-size: 17px; margin: 22px 0 8px; padding-bottom: 3px;
     border-bottom: 2px solid var(--accent); }
.meta { color: var(--muted); font-size: 12px; margin-bottom: 14px; }
.kpis { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0; }
.kpi { border: 1px solid var(--line); border-radius: 6px; padding: 6px 10px;
       min-width: 120px; background: var(--soft); }
.kpi .label { font-size: 10px; color: var(--muted); text-transform: uppercase;
              letter-spacing: .04em; }
.kpi .value { font-size: 16px; font-weight: 600; }
.kpi.bad .value { color: var(--bad); } .kpi.good .value { color: var(--good); }
table { border-collapse: collapse; width: 100%; margin: 4px 0 12px; }
th, td { border-bottom: 1px solid var(--line); padding: 3px 6px; text-align: left;
         vertical-align: top; }
th { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tr.bad td { color: var(--bad); font-weight: 600; }
tr.warn td { color: var(--warn); }
.pill { display: inline-block; font-size: 10px; font-weight: 600; padding: 0 6px;
        border-radius: 9px; border: 1px solid var(--line); background: var(--soft);
        color: var(--muted); }
.pill.forced { color: var(--warn); border-color: var(--warn); }
.pill.over { color: var(--bad); border-color: var(--bad); }
.note { background: var(--soft); border: 1px solid var(--line); border-radius: 6px;
        padding: 6px 10px; margin: 6px 0; font-size: 12px; color: var(--muted); }
footer { margin-top: 28px; font-size: 11px; color: var(--muted); }
@page { size: A4; margin: 14mm; }
@media print {
  body { max-width: none; padding: 0; font-size: 11px; }
  .kpi, table, tr, .note { break-inside: avoid; page-break-inside: avoid; }
  h2 { break-after: avoid; page-break-after: avoid; }
  .kpi { background: none; }
}
"""
