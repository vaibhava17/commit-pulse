"""Collect commits from GitHub or local git repositories into one JSON file.

Output (`commits.json`):
    {"meta": {...}, "commits": [{"ts": "2026-11-23T14:02:11+05:30", "label": "agents", "repo": "r-3fa9c1"}, ...]}

Only what the charts need is stored: timestamp (in your timezone), label and a repo key. Author names, emails and
messages are used for classification and then dropped. Repo names are hashed unless `--keep-repo-names` is given.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from .classify import Classifier

SEP = "\x1f"


def parse_tz(s: str) -> timezone:
    """'+05:30', '-08:00', 'UTC' → tzinfo."""
    if s.upper() in ("UTC", "Z", "+00:00"):
        return timezone.utc
    sign = 1 if s[0] == "+" else -1
    h, m = s[1:].split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


def repo_key(name: str, keep: bool) -> str:
    return name if keep else "r-" + hashlib.sha256(name.encode()).hexdigest()[:6]


# ---------- GitHub ----------

class GitHub:
    """Tiny GitHub REST client: the `gh` CLI when available (uses its login), else GITHUB_TOKEN over urllib."""

    def __init__(self):
        self.gh = shutil.which("gh")
        self.token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not self.gh and not self.token:
            raise SystemExit("need the GitHub CLI (`gh auth login`) or a GITHUB_TOKEN environment variable")

    def pages(self, path: str) -> Iterator[Any]:
        if self.gh:
            # --jq '.[]' prints one compact JSON object per line across all pages (robust to any message text)
            r = subprocess.run([self.gh, "api", "--paginate", path, "--jq", ".[]"], capture_output=True, text=True)
            if r.returncode:
                if "409" in r.stderr or "empty" in r.stderr.lower():
                    return                                  # empty repository
                raise RuntimeError(f"gh api {path}: {r.stderr.strip()[:300]}")
            for line in r.stdout.splitlines():
                if line.strip():
                    yield json.loads(line)
            return
        url = f"https://api.github.com/{path.lstrip('/')}"
        while url:
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}",
                                                       "Accept": "application/vnd.github+json",
                                                       "User-Agent": "commit-pulse"})
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read())
                    link = resp.headers.get("Link", "")
            except urllib.error.HTTPError as e:
                if e.code == 409:                           # empty repository
                    return
                raise
            yield from data
            url = next((p.split(";")[0].strip(" <>") for p in link.split(",") if 'rel="next"' in p), None)

    def login(self) -> str:
        try:
            return next(iter([u for u in [self._get("user")] if u]), {}).get("login", "")
        except Exception:
            return ""

    def _get(self, path: str) -> dict:
        if self.gh:
            r = subprocess.run([self.gh, "api", path], capture_output=True, text=True)
            return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
        req = urllib.request.Request(f"https://api.github.com/{path}", headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json", "User-Agent": "commit-pulse"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())

    def repos(self, owner: str, kind: str) -> list[dict]:
        if kind == "org":
            path = f"orgs/{owner}/repos?per_page=100&type=all"
        elif self.login().lower() == owner.lower():
            # the authenticated user's own repos, private ones included
            path = "user/repos?per_page=100&affiliation=owner"
        else:
            path = f"users/{owner}/repos?per_page=100&type=owner"   # someone else: public repos only
        return [r for r in self.pages(path) if r.get("owner", {}).get("login", "").lower() == owner.lower()]

    def commits(self, owner: str, repo: str, since: str, until: str | None) -> Iterator[dict]:
        q = {"per_page": 100, "since": since}
        if until:
            q["until"] = until
        for c in self.pages(f"repos/{owner}/{repo}/commits?{urllib.parse.urlencode(q)}"):
            yield {
                "date": c["commit"]["author"]["date"],
                "author_name": c["commit"]["author"].get("name") or "",
                "author_email": c["commit"]["author"].get("email") or "",
                "committer_name": (c["commit"].get("committer") or {}).get("name") or "",
                "message": c["commit"].get("message") or "",
            }


def from_github(cfg: dict, clf: Classifier, tz: timezone, keep_names: bool, log=print) -> tuple[list[dict], dict]:
    gh = GitHub()
    owner, kind = cfg["owner"], cfg.get("kind", "user")
    since = cfg.get("since", "2026-01-01") + "T00:00:00Z"
    until = (cfg["until"] + "T23:59:59Z") if cfg.get("until") else None
    exclude = {x.lower() for x in cfg.get("exclude_repos", [])}
    out, n_repos = [], 0
    for r in sorted(gh.repos(owner, kind), key=lambda r: r["name"]):
        if r["name"].lower() in exclude or (r.get("fork") and not cfg.get("include_forks")) \
                or (r.get("private") and not cfg.get("include_private", True)):
            continue
        got = 0
        for c in gh.commits(owner, r["name"], since, until):
            out.append(_record(c, clf, tz, repo_key(r["name"], keep_names)))
            got += 1
        if got:
            n_repos += 1
            log(f"  {r['name'] if keep_names else repo_key(r['name'], False)}: {got}")
    return out, {"source": "github", "owner": owner, "kind": kind, "repos_with_commits": n_repos}


# ---------- local git ----------

def from_local(paths: Iterable[str], cfg: dict, clf: Classifier, tz: timezone, keep_names: bool, log=print):
    fmt = SEP.join(["%aI", "%an", "%ae", "%cn", "%s"])
    since, until = cfg.get("since", "2026-01-01"), cfg.get("until")
    out, n = [], 0
    for p in paths:
        p = Path(p).expanduser()
        if not (p / ".git").exists() and not p.name.endswith(".git"):
            log(f"  skip {p}: not a git repository")
            continue
        args = ["git", "-C", str(p), "log", "--all" if cfg.get("all_branches") else "HEAD",
                f"--since={since}", f"--format={fmt}"]
        if until:
            args.append(f"--until={until} 23:59:59")
        r = subprocess.run(args, capture_output=True, text=True)
        if r.returncode:
            log(f"  skip {p}: {r.stderr.strip()[:120]}")
            continue
        got = 0
        for line in r.stdout.splitlines():
            f = line.split(SEP)
            if len(f) < 5:
                continue
            c = {"date": f[0], "author_name": f[1], "author_email": f[2], "committer_name": f[3], "message": f[4]}
            out.append(_record(c, clf, tz, repo_key(p.name, keep_names)))
            got += 1
        if got:
            n += 1
            log(f"  {p.name if keep_names else repo_key(p.name, False)}: {got}")
    return out, {"source": "local", "repos_with_commits": n}


def _record(c: dict, clf: Classifier, tz: timezone, repo: str) -> dict:
    ts = datetime.fromisoformat(c["date"].replace("Z", "+00:00")).astimezone(tz)
    return {"ts": ts.isoformat(timespec="seconds"), "label": clf.label(c), "repo": repo}


def collect(cfg: dict, local_paths: list[str] | None, keep_names: bool, log=print) -> dict:
    tz = parse_tz(cfg.get("timezone", "UTC"))
    clf = Classifier(cfg.get("rules", []), cfg.get("default_label", "other"), cfg.get("merge_label", "merge"))
    if local_paths:
        commits, meta = from_local(local_paths, cfg, clf, tz, keep_names, log)
    else:
        if not cfg.get("owner"):
            raise SystemExit("config needs \"owner\" (GitHub user or org), or pass local repo paths")
        commits, meta = from_github(cfg, clf, tz, keep_names, log)
    commits.sort(key=lambda c: c["ts"])
    meta.update(since=cfg.get("since", "2026-01-01"), until=cfg.get("until"), timezone=cfg.get("timezone", "UTC"),
                collected_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), repo_names_hashed=not keep_names,
                labels=cfg.get("labels", {}))
    return {"meta": meta, "commits": commits}
