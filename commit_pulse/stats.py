"""Aggregate a commits.json into daily / weekly / hourly counts and a Markdown (or JSON) summary."""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

DEFAULT_LABELS = {
    "me": {"name": "me", "color": "#d4a72c"},
    "agents": {"name": "agents", "color": "#2fa39a"},
    "automation": {"name": "automation", "color": "#8a8f98"},
}


def series_labels(data: dict, include: list[str] | None = None) -> list[str]:
    """Labels drawn in charts: --labels, else the config's `labels` order, else every label except merge/other."""
    if include:
        return include
    cfg = list((data.get("meta") or {}).get("labels") or {})
    if cfg:
        return cfg
    seen = Counter(c["label"] for c in data["commits"])
    return [l for l, _ in seen.most_common() if l not in ("merge", "other")]


def label_style(data: dict, label: str, i: int) -> dict:
    palette = ["#d4a72c", "#2fa39a", "#8a8f98", "#c2577a", "#5b8def", "#8fbf4f"]
    cfg = (data.get("meta") or {}).get("labels") or {}
    st = {**DEFAULT_LABELS.get(label, {}), **cfg.get(label, {})}
    return {"name": st.get("name", label), "color": st.get("color", palette[i % len(palette)])}


def aggregate(data: dict, labels: list[str], since: str | None = None, until: str | None = None) -> dict[str, Any]:
    days: dict[date, Counter] = defaultdict(Counter)
    hours: dict[int, Counter] = defaultdict(Counter)
    repos_per_day: dict[date, set] = defaultdict(set)
    merges: Counter = Counter()
    for c in data["commits"]:
        ts = datetime.fromisoformat(c["ts"])
        d = ts.date()
        if (since and d.isoformat() < since) or (until and d.isoformat() > until):
            continue
        if c["label"] == "merge":
            merges[d] += 1
            continue
        if c["label"] not in labels:
            continue
        days[d][c["label"]] += 1
        hours[ts.hour][c["label"]] += 1
        repos_per_day[d].add(c.get("repo"))
    return {"days": days, "hours": hours, "repos_per_day": repos_per_day, "merges": merges}


def iso_week(d: date) -> tuple[int, int]:
    y, w, _ = d.isocalendar()
    return y, w


def summary(data: dict, labels: list[str], split: str | None = None, since: str | None = None,
            until: str | None = None) -> dict[str, Any]:
    agg = aggregate(data, labels, since, until)
    days = agg["days"]
    if not days:
        return {"commits": 0}
    first, last = min(days), max(days)
    total = Counter()
    for c in days.values():
        total.update(c)
    peak_day = max(days, key=lambda d: sum(days[d].values()))
    weeks: Counter = Counter()
    for d, c in days.items():
        weeks[iso_week(d)] += sum(c.values())
    out: dict[str, Any] = {
        "range": [first.isoformat(), last.isoformat()],
        "commits": sum(total.values()),
        "by_label": dict(total),
        "share": {k: round(100 * v / max(1, sum(total.values())), 1) for k, v in total.items()},
        "active_days": len(days),
        "peak_day": {"date": peak_day.isoformat(), "commits": sum(days[peak_day].values()),
                     "by_label": dict(days[peak_day]), "repos": len(agg["repos_per_day"][peak_day])},
        "peak_week": {"week": "%d-W%02d" % max(weeks, key=weeks.get), "commits": max(weeks.values())},
        "merges": sum(agg["merges"].values()),
    }
    if split:
        sd = date.fromisoformat(split)
        for name, sel in (("before", lambda d: d < sd), ("after", lambda d: d >= sd)):
            ds = [d for d in days if sel(d)]
            if not ds:
                continue
            span_weeks = sorted({iso_week(d) for d in ds})
            # include weeks with zero commits inside the period
            lo, hi = min(ds), max(ds)
            all_weeks = sorted({iso_week(date.fromordinal(o)) for o in range(lo.toordinal(), hi.toordinal() + 1)})
            wk = [weeks.get(w, 0) for w in all_weeks]
            tot = Counter()
            for d in ds:
                tot.update(days[d])
            out[name] = {
                "range": [lo.isoformat(), hi.isoformat()], "commits": sum(tot.values()), "by_label": dict(tot),
                "weeks": len(all_weeks), "zero_weeks": sum(1 for x in wk if x == 0),
                "per_week_avg": round(sum(wk) / max(1, len(wk)), 1), "per_week_max": max(wk),
                "per_active_day_median": statistics.median(sum(days[d].values()) for d in ds),
                "merges": sum(v for d, v in agg["merges"].items() if sel(d)),
                "active_weeks": len(span_weeks),
            }
    return out


def markdown(s: dict[str, Any], data: dict, labels: list[str]) -> str:
    if not s.get("commits"):
        return "No commits in range.\n"
    name = lambda l: label_style(data, l, labels.index(l) if l in labels else 0)["name"]
    lines = [f"# commit-pulse summary ({s['range'][0]} to {s['range'][1]})", "",
             f"- **Commits:** {s['commits']} (" + ", ".join(f"{name(k)} {v} ({s['share'][k]}%)"
                                                     for k, v in sorted(s['by_label'].items(), key=lambda x: -x[1])) + ")",
             f"- **Active days:** {s['active_days']}",
             f"- **Peak day:** {s['peak_day']['date']}: {s['peak_day']['commits']} commits across "
             f"{s['peak_day']['repos']} repositories",
             f"- **Peak week:** {s['peak_week']['week']}: {s['peak_week']['commits']} commits",
             f"- **Merges:** {s['merges']}"]
    for part in ("before", "after"):
        if part in s:
            p = s[part]
            lines += ["", f"## {part.capitalize()} ({p['range'][0]} to {p['range'][1]})", "",
                      f"- {p['commits']} commits over {p['weeks']} weeks: average {p['per_week_avg']}/week, "
                      f"max {p['per_week_max']}, {p['zero_weeks']} weeks with none",
                      f"- by label: " + ", ".join(f"{name(k)} {v}" for k, v in p['by_label'].items()),
                      f"- median per active day: {p['per_active_day_median']}; merges: {p['merges']}"]
    return "\n".join(lines) + "\n"
