"""commit-pulse command line.

  commit-pulse collect --config pulse.json [--local PATH ...] [--keep-repo-names] [-o commits.json]
  commit-pulse stats commits.json [--split YYYY-MM-DD] [--since ...] [--until ...] [--json]
  commit-pulse charts commits.json -o charts/ [--split YYYY-MM-DD --split-text "agents start"] [--since/--until]
  commit-pulse graph spec.json -o graph.svg
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .charts import git_graph, heatmap, hours, weekly
from .collect import collect
from .stats import markdown, series_labels, summary


def _load(p: str) -> dict:
    return json.loads(Path(p).read_text())


def cmd_collect(a) -> int:
    cfg = _load(a.config) if a.config else {}
    if a.since:
        cfg["since"] = a.since
    if a.until:
        cfg["until"] = a.until
    log = (lambda *x: None) if a.quiet else (lambda *x: print(*x, file=sys.stderr))
    data = collect(cfg, a.local, a.keep_repo_names, log)
    Path(a.output).write_text(json.dumps(data, indent=None, separators=(",", ":")))
    print(f"{len(data['commits'])} commits from {data['meta']['repos_with_commits']} repositories → {a.output}",
          file=sys.stderr)
    return 0


def cmd_stats(a) -> int:
    data = _load(a.data)
    labels = series_labels(data, a.labels.split(",") if a.labels else None)
    s = summary(data, labels, a.split, a.since, a.until)
    print(json.dumps(s, indent=1) if a.json else markdown(s, data, labels), end="" if not a.json else "\n")
    return 0


def cmd_charts(a) -> int:
    data = _load(a.data)
    labels = series_labels(data, a.labels.split(",") if a.labels else None)
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    s = summary(data, labels, a.split, a.since, a.until)
    if not s.get("commits"):
        print("no commits in range", file=sys.stderr)
        return 1
    who = " + ".join(labels)
    sub = a.subtitle
    if sub is None and "before" in s and "after" in s:
        sub = (f"Before: {s['before']['per_week_avg']} a week ({s['before']['zero_weeks']} of {s['before']['weeks']} "
               f"weeks with none). After: up to {s['after']['per_week_max']} a week.")
    (out / "commits-per-week.svg").write_text(
        weekly(data, labels, a.title or f"Commits per week ({who})", sub or "", a.split, a.split_text, a.since, a.until))
    p = s["peak_day"]
    (out / "every-day.svg").write_text(heatmap(
        data, labels, "Every day (brighter = more commits)",
        f"Peak (ringed): {p['date']}, {p['commits']} commits across {p['repos']} repositories.", a.since, a.until))
    notes = {int(k): v for k, v in (json.loads(a.hour_notes) if a.hour_notes else {}).items()}
    (out / "hour-of-day.svg").write_text(hours(
        data, labels, f"When the commits happen ({data['meta'].get('timezone', 'UTC')})", "", a.hours_since or a.since,
        a.until, notes))
    print(f"wrote {out}/commits-per-week.svg, every-day.svg, hour-of-day.svg", file=sys.stderr)
    return 0


def cmd_graph(a) -> int:
    Path(a.output).write_text(git_graph(_load(a.spec)))
    print(f"wrote {a.output}", file=sys.stderr)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="commit-pulse", description="Who writes your commits: humans, AI agents, automation.")
    ap.add_argument("--version", action="version", version=__version__)
    sp = ap.add_subparsers(dest="cmd", required=True)

    c = sp.add_parser("collect", help="fetch commits (GitHub or local repos) and classify them")
    c.add_argument("--config", help="JSON config (owner, since, timezone, rules, labels); see examples/")
    c.add_argument("--local", nargs="*", help="local git repository paths instead of GitHub")
    c.add_argument("--since"); c.add_argument("--until")
    c.add_argument("--keep-repo-names", action="store_true", help="store real repo names (default: hashed)")
    c.add_argument("-o", "--output", default="commits.json"); c.add_argument("-q", "--quiet", action="store_true")
    c.set_defaults(fn=cmd_collect)

    s = sp.add_parser("stats", help="summary as Markdown (or --json)")
    s.add_argument("data"); s.add_argument("--split", help="compare before/after this date (YYYY-MM-DD)")
    s.add_argument("--since"); s.add_argument("--until"); s.add_argument("--labels", help="comma list, chart order")
    s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_stats)

    ch = sp.add_parser("charts", help="write SVG charts")
    ch.add_argument("data"); ch.add_argument("-o", "--output", default="charts")
    ch.add_argument("--split"); ch.add_argument("--split-text", default="")
    ch.add_argument("--since"); ch.add_argument("--until"); ch.add_argument("--labels")
    ch.add_argument("--title"); ch.add_argument("--subtitle")
    ch.add_argument("--hours-since", help="hour-of-day chart only from this date (e.g. since agents started)")
    ch.add_argument("--hour-notes", help='JSON like {"3": "nightly backup"}')
    ch.set_defaults(fn=cmd_charts)

    g = sp.add_parser("graph", help="draw a git-graph lane diagram from a JSON spec")
    g.add_argument("spec"); g.add_argument("-o", "--output", default="git-graph.svg"); g.set_defaults(fn=cmd_graph)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
