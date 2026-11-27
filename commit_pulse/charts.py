"""SVG charts (no dependencies). Every chart carries its own dark card background, so it reads the same on light and
dark pages, in a README, a blog or a slide.

- weekly(): commits per ISO week, stacked by label, optional dashed marker at a split date
- heatmap(): GitHub-style grid, one cell per day, peak day ringed
- hours(): commits by hour of day, stacked by label
- git_graph(): a lane diagram ("git graph") drawn from a small JSON spec, for explaining a workflow
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from .stats import aggregate, iso_week, label_style

FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
BG, TITLE, SUB, INK, GRID = "#141a26", "#c9ccd1", "#9aa0a8", "#8a8f98", "rgba(138,143,152,0.25)"


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _svg(w: float, h: float, body: str, title: str) -> str:
    w, h = round(w), round(h)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label="{_esc(title)}" font-family="{FONT}"><title>{_esc(title)}</title>'
            f'<rect x="0" y="0" width="{w}" height="{h}" rx="14" fill="{BG}"/>{body}</svg>\n')


def _t(x, y, s, size=12, fill=INK, anchor="start", weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{_esc(s)}</text>')


def _nice_max(v: float) -> tuple[int, int]:
    """Axis max and step: 4 gridlines on a round number."""
    if v <= 0:
        return 4, 1
    raw = v / 4
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    step = int(math.ceil(step))
    return int(step * 4), step


def _legend(data, labels, x, y):
    out = ""
    for i, l in enumerate(labels):
        st = label_style(data, l, i)
        out += f'<rect x="{x:.1f}" y="{y - 9}" width="10" height="10" rx="2" fill="{st["color"]}"/>' + _t(x + 15, y, st["name"], 12)
        x += 30 + len(st["name"]) * 7.5
    return out


def _bars(x, base_y, bw, scale, counts, labels, data):
    out, y = "", base_y
    for i, l in enumerate(labels):
        h = counts.get(l, 0) * scale
        if h > 0:
            y -= h
            out += (f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(bw, 1):.1f}" height="{h:.1f}" rx="1.5" '
                    f'fill="{label_style(data, l, i)["color"]}"/>')
    return out


def weekly(data: dict, labels: list[str], title: str, subtitle: str = "", split: str | None = None,
           split_text: str = "", since: str | None = None, until: str | None = None) -> str:
    agg = aggregate(data, labels, since, until)
    days = agg["days"]
    if not days:
        return _svg(600, 120, _t(20, 60, "no commits in range", 14, TITLE), title)
    lo = date.fromisoformat(since) if since else min(days)
    hi = date.fromisoformat(until) if until else max(days)
    lo -= timedelta(days=lo.weekday())
    weeks = []
    d = lo
    while d <= hi:
        weeks.append(d)
        d += timedelta(days=7)
    wk = {w: {} for w in weeks}
    for day, c in days.items():
        w = day - timedelta(days=day.weekday())
        if w in wk:
            for k, v in c.items():
                wk[w][k] = wk[w].get(k, 0) + v
    W, H, L, R, T, B = 900, 380, 52, 20, 64, 46
    pw, ph = W - L - R, H - T - B
    ymax, step = _nice_max(max(sum(v.values()) for v in wk.values()))
    bw = pw / len(weeks)
    body = _t(L, 26, title, 15, TITLE, weight="bold") + (_t(L, 46, subtitle, 12, SUB) if subtitle else "")
    for yv in range(0, ymax + 1, step):
        y = T + ph - yv / ymax * ph
        body += f'<line x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>' + _t(L - 8, y + 4, yv, 11, anchor="end")
    for i, w in enumerate(weeks):
        body += _bars(L + i * bw + 1.5, T + ph, bw - 3, ph / ymax, wk[w], labels, data)
    every = 1 if len(weeks) <= 30 else 2 if len(weeks) <= 60 else 3       # month labels: skip some on long ranges
    last_month, shown = None, 0
    for i, w in enumerate(weeks):
        if w.month != last_month:
            if shown % every == 0:
                body += _t(L + (i + 0.5) * bw, H - B + 18, w.strftime("%b"), 11, anchor="middle")
            shown += 1
            last_month = w.month
    if split:
        sd = date.fromisoformat(split)
        idx = (sd - lo).days / 7
        if 0 <= idx <= len(weeks):
            x = L + idx * bw
            body += f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{T + ph}" stroke="{TITLE}" stroke-dasharray="4 4" opacity="0.6"/>'
            if split_text:
                body += _t(x - 8, T + 14, split_text, 12, TITLE, anchor="end")
    body += _legend(data, labels, L, H - 8)
    return _svg(W, H, body, title)


def heatmap(data: dict, labels: list[str], title: str, subtitle: str = "", since: str | None = None,
            until: str | None = None, ring_peak: bool = True) -> str:
    agg = aggregate(data, labels, since, until)
    days = agg["days"]
    if not days:
        return _svg(600, 120, _t(20, 60, "no commits in range", 14, TITLE), title)
    start = date.fromisoformat(since) if since else min(days)
    start -= timedelta(days=start.weekday())
    end = date.fromisoformat(until) if until else max(days)
    cols = (end - start).days // 7 + 1
    cell, gap = 13, 3
    W = max(600, 60 + cols * (cell + gap) + 20)
    H = 70 + 7 * (cell + gap) + 40
    totals = {d: sum(c.values()) for d, c in days.items()}
    peak = max(totals.values())
    q = sorted(v for v in totals.values() if v)
    cuts = [1] + [q[int(len(q) * f)] for f in (0.5, 0.8, 0.95)] if q else [1, 2, 3, 4]
    shades = ["rgba(138,143,152,0.16)", "#1f5f59", "#2a8079", "#2fa39a", "#6fd3c8"]
    level = lambda t: 0 if t == 0 else 1 + sum(1 for c in cuts[1:] if t >= c)
    body = _t(20, 26, title, 15, TITLE, weight="bold") + (_t(20, 46, subtitle, 12, SUB) if subtitle else "")
    peak_day = max(totals, key=totals.get)
    d = start
    while d <= end:
        c, r = (d - start).days // 7, d.weekday()
        t = totals.get(d, 0)
        x, y = 60 + c * (cell + gap), 64 + r * (cell + gap)
        body += f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5" fill="{shades[min(level(t), 4)]}"><title>{d}: {t}</title></rect>'
        if ring_peak and d == peak_day:
            body += f'<rect x="{x - 2}" y="{y - 2}" width="{cell + 4}" height="{cell + 4}" rx="3.5" fill="none" stroke="#d4a72c" stroke-width="2"/>'
        d += timedelta(days=1)
    for i, lab in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
        body += _t(52, 64 + i * (cell + gap) + 10, lab, 10, anchor="end")
    m = date(start.year, start.month, 1)
    while m <= end:
        if m >= start:
            body += _t(60 + ((m - start).days // 7) * (cell + gap), H - 18, m.strftime("%b"), 10)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    lx = W - 20 - 5 * (cell + 4) - 40
    body += _t(lx - 6, 46, "less", 10, anchor="end")
    for i, col in enumerate(shades):
        body += f'<rect x="{lx + i * (cell + 4)}" y="35" width="{cell}" height="{cell}" rx="2.5" fill="{col}"/>'
    body += _t(lx + 5 * (cell + 4) + 4, 46, "more", 10)
    return _svg(W, H, body, title)


def hours(data: dict, labels: list[str], title: str, subtitle: str = "", since: str | None = None,
          until: str | None = None, notes: dict[int, str] | None = None) -> str:
    agg = aggregate(data, labels, since, until)
    hrs = agg["hours"]
    W, H, L, T, B = 900, 360, 52, 64, 46
    pw, ph = W - L - 20, H - T - B
    ymax, step = _nice_max(max((sum(c.values()) for c in hrs.values()), default=1))
    bw = pw / 24
    body = _t(L, 26, title, 15, TITLE, weight="bold") + (_t(L, 46, subtitle, 12, SUB) if subtitle else "")
    for yv in range(0, ymax + 1, step):
        y = T + ph - yv / ymax * ph
        body += f'<line x1="{L}" x2="{W - 20}" y1="{y:.1f}" y2="{y:.1f}" stroke="{GRID}"/>' + _t(L - 8, y + 4, yv, 11, anchor="end")
    for h in range(24):
        body += _bars(L + h * bw + 3, T + ph, bw - 6, ph / ymax, hrs.get(h, {}), labels, data)
        if h % 3 == 0:
            body += _t(L + h * bw + bw / 2, H - B + 18, f"{h:02d}:00", 11, anchor="middle")
    for h, note in (notes or {}).items():
        top = T + ph - sum(hrs.get(h, {}).values()) / ymax * ph
        body += _t(L + h * bw + bw / 2, top - 10, note, 11, TITLE, anchor="middle")
    body += _legend(data, labels, L, H - 8)
    return _svg(W, H, body, title)


def git_graph(spec: dict[str, Any]) -> str:
    """Lane diagram from a spec:
    {"title": "...", "subtitle": "...", "width": 900,
     "lanes": [{"id": "main", "label": "main", "color": "#c9ccd1"}, {"id": "branch", "label": "agent branch"}, ...],
     "nodes": [{"lane": "main", "x": 200, "label": "issue filed", "sub": "by an agent or me", "above": true}, ...],
     "edges": [{"from": [lane, x], "to": [lane, x], "dashed": false}, ...],     # curves between lanes, lines along one
     "footer": ["line 1", "line 2"]}
    x is in pixels from the left edge (lane labels sit at x=30)."""
    W = spec.get("width", 900)
    lanes = spec["lanes"]
    palette = ["#c9ccd1", "#2fa39a", "#d4a72c", "#c2577a", "#5b8def"]
    lane_y = {l["id"]: 110 + i * 110 for i, l in enumerate(lanes)}
    lane_c = {l["id"]: l.get("color", palette[i % len(palette)]) for i, l in enumerate(lanes)}
    H = 110 + (len(lanes) - 1) * 110 + 60 + 20 * len(spec.get("footer", []))
    body = _t(30, 30, spec.get("title", ""), 15, TITLE, weight="bold")
    if spec.get("subtitle"):
        body += _t(30, 50, spec["subtitle"], 12, SUB)
    for l in lanes:
        body += _t(30, lane_y[l["id"]] + 4, l.get("label", l["id"]), 12, lane_c[l["id"]], weight="bold")
    for e in spec.get("edges", []):
        (la, xa), (lb, xb) = e["from"], e["to"]
        ya, yb = lane_y[la], lane_y[lb]
        col = lane_c[e.get("color_lane", lb if lb != lanes[0]["id"] else la)]
        dash = ' stroke-dasharray="6 5"' if e.get("dashed") else ""
        wdt = e.get("width", 3)
        if ya == yb:
            d = f"M {xa} {ya} L {xb} {yb}"
        else:
            mx = (xa + xb) / 2
            d = f"M {xa} {ya} C {mx} {ya}, {mx} {yb}, {xb} {yb}"
        body += f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{wdt}"{dash}/>'
    for n in spec.get("nodes", []):
        x, y, col = n["x"], lane_y[n["lane"]], lane_c[n["lane"]]
        above = n.get("above", n["lane"] == lanes[0]["id"])
        body += f'<circle cx="{x}" cy="{y}" r="8" fill="{BG}" stroke="{col}" stroke-width="3"/>'
        ty = y - 18 if above else y + 26
        body += _t(x, ty, n.get("label", ""), 11.5, TITLE, anchor="middle")
        if n.get("sub"):
            body += _t(x, ty - 14 if above else ty + 14, n["sub"], 10.5, SUB, anchor="middle")
    fy = 110 + (len(lanes) - 1) * 110 + 60
    for i, line in enumerate(spec.get("footer", [])):
        body += _t(W / 2, fy + i * 20, line, 12, SUB, anchor="middle")
    return _svg(W, H, body, spec.get("title", "git graph"))
