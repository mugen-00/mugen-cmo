"""Local HTML dashboard over the knowledge base, post metrics, and ledgers.

Reads only local data (cmo.db, taste_ledger.jsonl, loop log) -- no API calls,
no network. Output is a single self-contained HTML file; nothing leaves the
machine.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

# Daily reply volume the distribution playbook aims for.
REPLY_TARGET = (200, 250)


# ---------------------------------------------------------------- utilities

def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _compact(n: float) -> str:
    """1284 -> 1,284 ; 12900 -> 12.9K ; 4200000 -> 4.2M."""
    n = float(n)
    for cut, suffix in ((1_000_000, "M"), (10_000, "K")):
        if abs(n) >= cut:
            v = n / (1_000_000 if suffix == "M" else 1_000)
            return f"{v:.1f}".rstrip("0").rstrip(".") + suffix
    return f"{int(n):,}"


def _nice_max(vmax: float, ticks: int = 4) -> tuple[float, list[float]]:
    """Round vmax up to a clean tick step; return (top, tick values)."""
    if vmax <= 0:
        return 1, [0, 1]
    raw = vmax / ticks
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 0.1
    for mult in (1, 2, 2.5, 5, 10):
        step = mag * mult
        if step * ticks >= vmax:
            break
    top = step * ticks
    return top, [step * i for i in range(ticks + 1)]


def _short_date(iso: str) -> str:
    d = datetime.strptime(iso, "%Y-%m-%d")
    return d.strftime("%b %d").replace(" 0", " ")


# ---------------------------------------------------------------- SVG charts

CHART_W, CHART_H = 560, 230
ML, MR, MT, MB = 46, 12, 14, 26


def _frame(vmax_ticks: list[float], y_of) -> str:
    """Gridlines + y tick labels + baseline."""
    parts = []
    for t in vmax_ticks:
        y = y_of(t)
        parts.append(f'<line class="grid" x1="{ML}" y1="{y:.1f}" x2="{CHART_W - MR}" y2="{y:.1f}"/>')
        parts.append(f'<text class="tick" x="{ML - 6}" y="{y + 3.5:.1f}" text-anchor="end">{_compact(t)}</text>')
    base_y = y_of(0)
    parts.append(f'<line class="axis" x1="{ML}" y1="{base_y:.1f}" x2="{CHART_W - MR}" y2="{base_y:.1f}"/>')
    return "".join(parts)


def _x_labels(labels: list[str], x_of) -> str:
    """At most ~8 date labels along the x axis."""
    step = max(1, (len(labels) + 7) // 8)
    out = []
    for i, lab in enumerate(labels):
        if i % step and i != len(labels) - 1:
            continue
        out.append(
            f'<text class="tick" x="{x_of(i):.1f}" y="{CHART_H - 8}" '
            f'text-anchor="middle">{_esc(_short_date(lab))}</text>'
        )
    return "".join(out)


def _rounded_bar(x: float, y_top: float, w: float, y_base: float, r: float = 4) -> str:
    """Bar path: 4px rounded data-end, square at the baseline."""
    r = min(r, w / 2, max(0.0, y_base - y_top))
    return (
        f"M{x:.1f},{y_base:.1f} L{x:.1f},{y_top + r:.1f} "
        f"Q{x:.1f},{y_top:.1f} {x + r:.1f},{y_top:.1f} "
        f"L{x + w - r:.1f},{y_top:.1f} "
        f"Q{x + w:.1f},{y_top:.1f} {x + w:.1f},{y_top + r:.1f} "
        f"L{x + w:.1f},{y_base:.1f} Z"
    )


def bar_chart(days: list[str], values: list[float], unit: str,
              band: tuple[float, float] | None = None,
              band_label: str = "") -> str:
    """Single-series column chart; optional horizontal target band."""
    if not days:
        return ""
    top, ticks = _nice_max(max(max(values), band[1] if band else 0))
    plot_w, plot_h = CHART_W - ML - MR, CHART_H - MT - MB
    slot = plot_w / len(days)
    bw = min(24.0, slot * 0.62)

    def y_of(v):
        return MT + plot_h * (1 - v / top)

    def x_mid(i):
        return ML + slot * i + slot / 2

    svg = [_frame(ticks, y_of)]
    if band:
        y1, y0 = y_of(band[1]), y_of(band[0])
        svg.append(f'<rect class="band" x="{ML}" y="{y1:.1f}" width="{plot_w}" height="{y0 - y1:.1f}"/>')
        svg.append(
            f'<text class="tick" x="{CHART_W - MR - 4}" y="{y1 - 4:.1f}" '
            f'text-anchor="end">{_esc(band_label)}</text>'
        )
    for i, (day, v) in enumerate(zip(days, values)):
        x = x_mid(i) - bw / 2
        tip = f"{_compact(v)} {unit} · {_short_date(day)}"
        svg.append(
            f'<g class="bg"><path class="bar" d="{_rounded_bar(x, y_of(v), bw, y_of(0))}"/>'
            f'<rect class="hit" tabindex="0" x="{ML + slot * i:.1f}" y="{MT}" '
            f'width="{slot:.1f}" height="{plot_h}" data-tip="{_esc(tip)}"/></g>'
        )
    svg.append(_x_labels(days, x_mid))
    return (
        f'<svg viewBox="0 0 {CHART_W} {CHART_H}" role="img" '
        f'aria-label="{_esc(unit)} per day">{"".join(svg)}</svg>'
    )


def line_chart(days: list[str], values: list[float], unit: str) -> str:
    """Single-series line with area wash, end label, and crosshair hover."""
    if not days:
        return ""
    top, ticks = _nice_max(max(values))
    plot_w, plot_h = CHART_W - ML - MR, CHART_H - MT - MB
    slot = plot_w / max(1, len(days) - 1) if len(days) > 1 else 0

    def y_of(v):
        return MT + plot_h * (1 - v / top)

    def x_of(i):
        return ML + (slot * i if len(days) > 1 else plot_w / 2)

    pts = [(x_of(i), y_of(v)) for i, v in enumerate(values)]
    path = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = path + f" L{pts[-1][0]:.1f},{y_of(0):.1f} L{pts[0][0]:.1f},{y_of(0):.1f} Z"

    svg = [_frame(ticks, y_of)]
    svg.append(f'<path class="area" d="{area}"/>')
    svg.append(f'<path class="line" d="{path}"/>')
    col_w = slot if len(days) > 1 else plot_w
    for i, ((x, y), day, v) in enumerate(zip(pts, days, values)):
        tip = f"{_compact(v)} {unit} · {_short_date(day)}"
        svg.append(
            f'<g class="col">'
            f'<line class="xline" x1="{x:.1f}" y1="{MT}" x2="{x:.1f}" y2="{MT + plot_h}"/>'
            f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="4"/>'
            f'<rect class="hit" tabindex="0" x="{x - col_w / 2:.1f}" y="{MT}" '
            f'width="{col_w:.1f}" height="{plot_h}" data-tip="{_esc(tip)}"/></g>'
        )
    lx, ly = pts[-1]
    svg.append(
        f'<text class="endlabel" x="{lx - 8:.1f}" y="{ly - 10:.1f}" '
        f'text-anchor="end">{_compact(values[-1])}</text>'
    )
    svg.append(_x_labels(days, x_of))
    return (
        f'<svg viewBox="0 0 {CHART_W} {CHART_H}" role="img" '
        f'aria-label="{_esc(unit)} per day">{"".join(svg)}</svg>'
    )


def hbar_rows(rows: list[tuple[str, float]], css_class: str = "seq") -> str:
    """Horizontal bar list in HTML; every value directly labeled."""
    if not rows:
        return ""
    vmax = max(v for _, v in rows) or 1
    out = ['<div class="hbars">']
    for label, v in rows:
        pct = 100 * v / vmax
        out.append(
            f'<div class="hrow"><span class="hlabel">{_esc(label)}</span>'
            f'<span class="htrack"><span class="hfill {css_class} {css_class}-{_esc(label.lower())}" '
            f'style="width:{pct:.1f}%"></span></span>'
            f'<span class="hval">{_compact(v)}</span></div>'
        )
    out.append("</div>")
    return "".join(out)


# ---------------------------------------------------------------- engine

class DashboardEngine:
    def __init__(self, settings):
        self.settings = settings

    # -- data collection (all local reads) --------------------------------

    def collect(self, days: int = 30) -> dict:
        s = self.settings
        data: dict = {
            "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "days": days, "handle": None,
            "kb_total": 0, "kb_week": 0, "kb_by_day": [], "kb_by_category": [],
            "x_daily": [], "posts_tracked": 0, "top_posts": [],
        }
        since = (date.today() - timedelta(days=days - 1)).isoformat()
        week_ago = (date.today() - timedelta(days=7)).isoformat()

        if s.db_path.exists():
            db = sqlite3.connect(s.db_path)

            def q(sql: str, params=()) -> list:
                # A fresh install may not have created every table yet.
                try:
                    return db.execute(sql, params).fetchall()
                except sqlite3.OperationalError:
                    return []

            try:
                data["kb_total"] = (q("SELECT COUNT(*) FROM knowledge") or [(0,)])[0][0]
                data["kb_week"] = (q(
                    "SELECT COUNT(*) FROM knowledge WHERE DATE(created_at) >= ?",
                    (week_ago,)) or [(0,)])[0][0]
                data["kb_by_day"] = q(
                    "SELECT DATE(created_at) d, COUNT(*) FROM knowledge "
                    "WHERE DATE(created_at) >= ? GROUP BY d ORDER BY d", (since,))
                data["kb_by_category"] = q(
                    "SELECT category, COUNT(*) c FROM knowledge "
                    "GROUP BY category ORDER BY c DESC")

                # Whichever handle posted most recently is "our" account.
                handle_row = q(
                    "SELECT handle FROM post_metrics WHERE handle != '' "
                    "GROUP BY handle ORDER BY MAX(posted_at) DESC LIMIT 1")
                if handle_row:
                    h = data["handle"] = handle_row[0][0]
                    data["x_daily"] = q(
                        "SELECT posted_at, SUM(is_reply=0), SUM(is_reply=1), "
                        "SUM(impressions), SUM(engagements) FROM post_metrics "
                        "WHERE handle = ? AND posted_at >= ? "
                        "GROUP BY posted_at ORDER BY posted_at", (h, since))
                    data["posts_tracked"] = (q(
                        "SELECT COUNT(*) FROM post_metrics WHERE handle = ?",
                        (h,)) or [(0,)])[0][0]
                    data["top_posts"] = q(
                        "SELECT posted_at, text, permalink, impressions, "
                        "engagements, bookmarks FROM post_metrics "
                        "WHERE handle = ? AND is_reply = 0 AND text != '' "
                        "ORDER BY impressions DESC LIMIT 10", (h,))
            finally:
                db.close()

        data["taste"] = self._taste()
        data["loop_last"] = self._loop_last_tick()
        return data

    def _taste(self) -> dict:
        verdicts: dict[str, int] = {}
        hit = n = 0
        path = self.settings.taste_ledger_path
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("actual"):
                    v = r["actual"].get("verdict", "?")
                    verdicts[v] = verdicts.get(v, 0) + 1
                if r.get("hit") is not None:
                    n += 1
                    hit += 1 if r["hit"] else 0
        return {"verdicts": verdicts, "hit": hit, "n": n}

    def _loop_last_tick(self) -> str | None:
        log = self.settings.project_root / ".loop_state" / "loop.log"
        if not log.exists():
            return None
        last = None
        for m in re.finditer(r"CMO loop (\d{4}-\d{2}-\d{2})", log.read_text(encoding="utf-8")):
            last = m.group(1)
        return last

    # -- rendering ---------------------------------------------------------

    def render(self, data: dict) -> str:
        who = f"@{data['handle']}" if data["handle"] else "your account"
        tiles = self._tiles(data)
        cards = []

        if data["x_daily"]:
            dts = [r[0] for r in data["x_daily"]]
            replies = [r[2] for r in data["x_daily"]]
            imps = [r[3] for r in data["x_daily"]]
            cards.append(self._card(
                "Replies per day",
                f"{who} · target {REPLY_TARGET[0]}–{REPLY_TARGET[1]}/day",
                bar_chart(dts, replies, "replies", band=REPLY_TARGET,
                          band_label=f"target {REPLY_TARGET[0]}–{REPLY_TARGET[1]}")))
            cards.append(self._card(
                "Impressions per day", f"{who}, all tracked posts",
                line_chart(dts, imps, "impressions")))
        else:
            cards.append(self._card(
                "X analytics", "",
                '<p class="empty">No post metrics yet. Drop X CSV exports in '
                "<code>data/analytics/</code> and run <code>mugen-cmo metrics import</code>.</p>"))

        if data["kb_by_day"]:
            cards.append(self._card(
                "Knowledge base growth", f"insights ingested per day, last {data['days']} days",
                bar_chart([r[0] for r in data["kb_by_day"]],
                          [r[1] for r in data["kb_by_day"]], "insights")))
        if data["kb_by_category"]:
            cards.append(self._card(
                "Knowledge by category", f'{data["kb_total"]} insights total',
                hbar_rows([(c or "uncategorized", n) for c, n in data["kb_by_category"]])))

        t = data["taste"]
        if t["verdicts"]:
            order = [k for k in ("KEEP", "EDIT", "KILL") if k in t["verdicts"]]
            order += [k for k in t["verdicts"] if k not in order]
            rows = [(k, t["verdicts"][k]) for k in order]
            pct = round(100 * t["hit"] / t["n"]) if t["n"] else 0
            meter = (
                f'<div class="meterwrap"><span class="meterlabel">predict-vs-actual hit rate '
                f'({t["hit"]}/{t["n"]})</span>'
                f'<div class="meter"><div class="meterfill" style="width:{pct}%"></div></div>'
                f'<span class="meterval">{pct}%</span></div>'
            )
            cards.append(self._card("Taste sim", "the founder's recorded verdicts on drafts",
                                    hbar_rows(rows, css_class="verdict") + meter))

        subtitle = (f"{who} · " if data["handle"] else "") + \
            f"generated {data['generated']} · local data only"
        return TEMPLATE.format(tiles=tiles, cards="".join(cards),
                               posts=self._top_posts(data), table=self._table(data),
                               subtitle=_esc(subtitle))

    @staticmethod
    def _top_posts(data: dict) -> str:
        posts = data.get("top_posts") or []
        if not posts:
            return ""
        rows = []
        for posted_at, text, permalink, imp, eng, bk in posts:
            er = f"{100 * eng / imp:.1f}%" if imp else "—"
            link = (f'<a href="{_esc(permalink)}" target="_blank" rel="noopener">open</a>'
                    if permalink else "")
            rows.append(
                f'<tr><td class="pdate">{_esc(_short_date(posted_at))}</td>'
                f'<td class="ptext">{_esc(text)}</td>'
                f"<td>{imp:,}</td><td>{eng:,}</td><td>{er}</td><td>{bk}</td>"
                f'<td>{link}</td></tr>'
            )
        return (
            '<section class="card postscard"><h2>Top posts</h2>'
            f'<p class="subtitle">@{_esc(data["handle"])} originals by impressions '
            "(replies excluded)</p>"
            "<table><thead><tr><th>Date</th><th>Post</th><th>Impr.</th>"
            "<th>Eng.</th><th>ER</th><th>Bkm.</th><th></th></tr></thead>"
            f'<tbody>{"".join(rows)}</tbody></table></section>'
        )

    def _tiles(self, data: dict) -> str:
        spark = ""
        if data["kb_by_day"]:
            pts = [n for _, n in data["kb_by_day"][-12:]]
            top = max(pts) or 1
            w, h = 72, 22
            step = w / max(1, len(pts) - 1)
            coords = [(i * step, h - (h - 3) * v / top) for i, v in enumerate(pts)]
            path = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in coords)
            lx, ly = coords[-1]
            spark = (
                f'<svg class="spark" viewBox="0 0 {w} {h}" aria-hidden="true">'
                f'<path d="{path}"/><circle cx="{lx:.1f}" cy="{ly:.1f}" r="2.5"/></svg>'
            )

        t = data["taste"]
        hit_txt = f'{round(100 * t["hit"] / t["n"])}%' if t["n"] else "—"
        replies_now = data["x_daily"][-1][2] if data["x_daily"] else None
        replies_txt = _compact(replies_now) if replies_now is not None else "—"
        gap = ""
        if replies_now is not None:
            diff = replies_now - REPLY_TARGET[0]
            cls = "up" if diff >= 0 else "down"
            gap = (f'<span class="delta {cls}">{"+" if diff >= 0 else ""}{diff} '
                   f"vs {REPLY_TARGET[0]} floor</span>")

        # Fourth tile: loop health where the daily loop runs, else corpus size.
        loop = data["loop_last"]
        if loop:
            fresh = loop == date.today().isoformat()
            tile4 = self._tile(
                "Loop tick", _short_date(loop),
                f'<span class="status {"good" if fresh else "crit"}">'
                f'{"● ran today" if fresh else "● stale"}</span>')
        else:
            tile4 = self._tile(
                "Posts tracked", _compact(data["posts_tracked"]),
                '<span class="sub">via metrics import</span>')

        return (
            '<div class="tiles">'
            + self._tile("Knowledge base", _compact(data["kb_total"]),
                         f'<span class="delta up">+{data["kb_week"]} this week</span>{spark}')
            + self._tile("Taste hit rate", hit_txt,
                         f'<span class="sub">{t["n"]} scored predictions</span>')
            + self._tile(f'Replies · {_short_date(data["x_daily"][-1][0])}'
                         if data["x_daily"] else "Replies/day",
                         replies_txt, gap or '<span class="sub">no data</span>')
            + tile4
            + "</div>"
        )

    @staticmethod
    def _tile(label: str, value: str, sub: str) -> str:
        return (f'<div class="tile"><span class="tlabel">{_esc(label)}</span>'
                f'<span class="tvalue">{value}</span><span class="tsub">{sub}</span></div>')

    @staticmethod
    def _card(title: str, subtitle: str, body: str) -> str:
        sub = f'<p class="subtitle">{_esc(subtitle)}</p>' if subtitle else ""
        return (f'<section class="card"><h2>{_esc(title)}</h2>{sub}{body}</section>')

    @staticmethod
    def _table(data: dict) -> str:
        if not data["x_daily"]:
            return ""
        rows = "".join(
            f"<tr><td>{_esc(d)}</td><td>{p}</td><td>{r}</td>"
            f"<td>{imp:,}</td><td>{eng:,}</td></tr>"
            for d, p, r, imp, eng in data["x_daily"]
        )
        return (
            "<details class=\"card tablecard\"><summary>Daily data table</summary>"
            "<table><thead><tr><th>Date</th><th>Posts</th><th>Replies</th>"
            "<th>Impressions</th><th>Engagements</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></details>"
        )

    def run(self, output: str | None = None, days: int = 30,
            open_browser: bool = True) -> Path:
        out = Path(output).expanduser() if output else self.settings.data_dir / "dashboard.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.render(self.collect(days)), encoding="utf-8")
        # ChromeOS (Crostini): the browser runs outside the Linux container and
        # cannot read container file:// paths, so mirror the file into the
        # shared Downloads folder and point the browser there instead.
        crostini = Path("/mnt/chromeos/MyFiles/Downloads")
        if output is None and crostini.is_dir():
            shared = crostini / "mugen-cmo-dashboard.html"
            shared.write_bytes(out.read_bytes())
            out = shared
        if open_browser:
            webbrowser.open(out.as_uri())
        return out


# ---------------------------------------------------------------- template

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>mugen-cmo dashboard</title>
<style>
:root {{
  color-scheme: light;
  --page: #f9f9f7; --surface: #fcfcfb;
  --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.10);
  --s1: #2a78d6; --s2: #eb6834; --seq: #256abf;
  --good: #0ca30c; --warn: #fab219; --crit: #d03b3b;
  --good-text: #006300;
  --meter-track: #cde2fb; --meter-fill: #2a78d6;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    color-scheme: dark;
    --page: #0d0d0d; --surface: #1a1a19;
    --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
    --grid: #2c2c2a; --axis: #383835; --border: rgba(255,255,255,0.10);
    --s1: #3987e5; --s2: #d95926; --seq: #3987e5;
    --good-text: #0ca30c;
    --meter-track: #104281; --meter-fill: #3987e5;
  }}
}}
* {{ box-sizing: border-box; margin: 0; }}
body {{
  background: var(--page); color: var(--ink);
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
  padding: 28px 20px 60px;
}}
.wrap {{ max-width: 1160px; margin: 0 auto; }}
header h1 {{ font-size: 20px; font-weight: 650; }}
header p {{ color: var(--muted); font-size: 12px; margin-top: 2px; }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px,1fr));
         gap: 12px; margin: 20px 0; }}
.tile {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
        padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }}
.tlabel {{ font-size: 12px; color: var(--ink-2); }}
.tvalue {{ font-size: 30px; font-weight: 600; }}
.tsub {{ font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 8px; }}
.delta.up {{ color: var(--good-text); }}
.delta.down {{ color: var(--crit); }}
.status.good {{ color: var(--good-text); }}
.status.crit {{ color: var(--crit); }}
.spark {{ overflow: visible; }}
.spark path {{ fill: none; stroke: var(--axis); stroke-width: 1.5; }}
.spark circle {{ fill: var(--s1); }}
.grid-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px,1fr));
              gap: 12px; }}
.card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
        padding: 16px 18px; }}
.card h2 {{ font-size: 14px; font-weight: 600; }}
.subtitle {{ font-size: 12px; color: var(--muted); margin: 1px 0 8px; }}
.card svg {{ width: 100%; height: auto; display: block; margin-top: 6px; }}
.empty {{ color: var(--muted); font-size: 13px; padding: 12px 0; }}
.empty code {{ font-size: 12px; }}

svg .grid {{ stroke: var(--grid); stroke-width: 1; }}
svg .axis {{ stroke: var(--axis); stroke-width: 1; }}
svg .tick {{ fill: var(--muted); font-size: 10px; }}
svg .endlabel {{ fill: var(--ink-2); font-size: 11px; font-weight: 600; }}
svg .bar {{ fill: var(--s1); }}
svg .band {{ fill: var(--muted); opacity: 0.12; }}
svg .line {{ fill: none; stroke: var(--s1); stroke-width: 2;
            stroke-linejoin: round; stroke-linecap: round; }}
svg .area {{ fill: var(--s1); opacity: 0.1; }}
svg .dot {{ fill: var(--s1); stroke: var(--surface); stroke-width: 2; }}
svg .xline {{ stroke: var(--grid); stroke-width: 1; opacity: 0; }}
svg .hit {{ fill: transparent; outline: none; }}
svg g.bg:hover .bar, svg g.bg:focus-within .bar {{ filter: brightness(1.15); }}
svg g.col:hover .xline, svg g.col:focus-within .xline {{ opacity: 1; }}
svg g.col:hover .dot, svg g.col:focus-within .dot {{ r: 5; }}

.hbars {{ display: flex; flex-direction: column; gap: 7px; margin-top: 10px; }}
.hrow {{ display: grid; grid-template-columns: 150px 1fr 48px; gap: 10px;
        align-items: center; }}
.hlabel {{ font-size: 12px; color: var(--ink-2); text-align: right; overflow: hidden;
          text-overflow: ellipsis; white-space: nowrap; }}
.htrack {{ display: block; }}
.hfill {{ display: block; height: 14px; border-radius: 0 4px 4px 0;
         background: var(--seq); min-width: 2px; }}
.verdict-keep {{ background: var(--good); }}
.verdict-edit {{ background: var(--warn); }}
.verdict-kill {{ background: var(--crit); }}
.hval {{ font-size: 12px; color: var(--ink-2); font-variant-numeric: tabular-nums; }}

.meterwrap {{ display: grid; grid-template-columns: 1fr auto; gap: 4px 10px;
             align-items: center; margin-top: 16px; }}
.meterlabel {{ grid-column: 1 / -1; font-size: 12px; color: var(--muted); }}
.meter {{ height: 8px; border-radius: 4px; background: var(--meter-track);
         overflow: hidden; }}
.meterfill {{ height: 100%; background: var(--meter-fill); border-radius: 4px; }}
.meterval {{ font-size: 13px; font-weight: 600; }}

.postscard {{ margin-top: 12px; overflow-x: auto; }}
.postscard table {{ width: 100%; border-collapse: collapse; margin-top: 10px;
                   font-size: 13px; }}
.postscard th {{ text-align: left; color: var(--muted); font-weight: 500;
                border-bottom: 1px solid var(--grid); padding: 4px 8px;
                white-space: nowrap; }}
.postscard td {{ border-bottom: 1px solid var(--grid); padding: 6px 8px;
                vertical-align: top; font-variant-numeric: tabular-nums; }}
.postscard .pdate {{ white-space: nowrap; color: var(--ink-2); }}
.postscard .ptext {{ max-width: 560px; white-space: pre-line; color: var(--ink);
                    font-variant-numeric: normal; }}
.postscard a {{ color: var(--s1); }}

.tablecard {{ margin-top: 12px; }}
.tablecard summary {{ cursor: pointer; font-size: 13px; font-weight: 600; }}
.tablecard table {{ width: 100%; border-collapse: collapse; margin-top: 10px;
                   font-size: 13px; }}
.tablecard th {{ text-align: left; color: var(--muted); font-weight: 500;
                border-bottom: 1px solid var(--grid); padding: 4px 8px; }}
.tablecard td {{ border-bottom: 1px solid var(--grid); padding: 4px 8px;
                font-variant-numeric: tabular-nums; }}

#tip {{ position: fixed; pointer-events: none; background: var(--ink);
       color: var(--page); font-size: 12px; padding: 5px 9px; border-radius: 6px;
       opacity: 0; transition: opacity .08s; z-index: 10; white-space: pre-line; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>mugen-cmo</h1>
    <p>{subtitle}</p>
  </header>
  {tiles}
  <div class="grid-cards">{cards}</div>
  {posts}
  {table}
</div>
<div id="tip" role="status"></div>
<script>
(function () {{
  var tip = document.getElementById("tip");
  function show(el, x, y) {{
    tip.textContent = el.getAttribute("data-tip");
    tip.style.opacity = 1;
    var r = tip.getBoundingClientRect();
    x = Math.min(x + 12, window.innerWidth - r.width - 8);
    y = Math.max(y - r.height - 10, 4);
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  }}
  document.querySelectorAll("[data-tip]").forEach(function (el) {{
    el.addEventListener("pointermove", function (e) {{ show(el, e.clientX, e.clientY); }});
    el.addEventListener("pointerleave", function () {{ tip.style.opacity = 0; }});
    el.addEventListener("focus", function () {{
      var r = el.getBoundingClientRect();
      show(el, r.left + r.width / 2, r.top);
    }});
    el.addEventListener("blur", function () {{ tip.style.opacity = 0; }});
  }});
}})();
</script>
</body>
</html>
"""
