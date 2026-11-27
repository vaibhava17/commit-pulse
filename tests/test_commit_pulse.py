"""Tests (stdlib unittest): python -m unittest discover -s tests"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from commit_pulse.classify import Classifier  # noqa: E402
from commit_pulse.charts import git_graph, heatmap, hours, weekly  # noqa: E402
from commit_pulse.collect import collect, parse_tz  # noqa: E402
from commit_pulse.stats import summary  # noqa: E402

RULES = [
    {"label": "automation", "message_regex": "^(nightly backup|daily batch:)"},
    {"label": "automation", "author_name_regex": r"\[bot\]$"},
    {"label": "agents", "author_name": ["agent-box"]},
    {"label": "me", "author_name": ["Jane Doe", "jane"]},
]


def c(name, msg="fix: x", email="x@y", committer="x"):
    return {"author_name": name, "author_email": email, "committer_name": committer, "message": msg}


class Classify(unittest.TestCase):
    def setUp(self):
        self.k = Classifier(RULES)

    def test_labels(self):
        self.assertEqual(self.k.label(c("Jane Doe")), "me")
        self.assertEqual(self.k.label(c("JANE")), "me")                       # case-insensitive
        self.assertEqual(self.k.label(c("agent-box")), "agents")
        self.assertEqual(self.k.label(c("agent-box", "nightly backup 03:00")), "automation")   # first rule wins
        self.assertEqual(self.k.label(c("dependabot[bot]")), "automation")
        self.assertEqual(self.k.label(c("Someone Else")), "other")
        self.assertEqual(self.k.label(c("Jane Doe", "Merge pull request #12 from x/y")), "merge")

    def test_bad_rules(self):
        with self.assertRaises(ValueError):
            Classifier([{"label": "x", "author": "typo"}])
        with self.assertRaises(ValueError):
            Classifier([{"label": "x"}])

    def test_tz(self):
        self.assertEqual(str(parse_tz("+05:30")), "UTC+05:30")


class LocalEndToEnd(unittest.TestCase):
    def test_local_repo(self):
        with tempfile.TemporaryDirectory() as t:
            repo = Path(t) / "demo"
            repo.mkdir()
            run = lambda *a, env=None: subprocess.run(a, cwd=repo, check=True, capture_output=True, env=env)
            run("git", "init", "-q", "-b", "main")
            for i, (who, msg, when) in enumerate([
                ("Jane Doe", "feat: a", "2026-01-05T10:00:00+00:00"),
                ("agent-box", "fix: b", "2026-03-02T22:00:00+00:00"),
                ("agent-box", "fix: c", "2026-03-02T23:00:00+00:00"),
                ("agent-box", "nightly backup", "2026-03-03T03:00:00+00:00"),
            ]):
                (repo / f"f{i}").write_text(str(i))
                run("git", "add", ".")
                env = {"GIT_AUTHOR_NAME": who, "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": who,
                       "GIT_COMMITTER_EMAIL": "a@b", "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when,
                       "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": t}
                run("git", "commit", "-q", "-m", msg, env=env)
            data = collect({"since": "2026-01-01", "timezone": "UTC", "rules": RULES,
                            "labels": {"me": {}, "agents": {}, "automation": {}}}, [str(repo)], False, lambda *a: None)
            self.assertEqual(len(data["commits"]), 4)
            self.assertTrue(data["commits"][0]["repo"].startswith("r-"))          # hashed by default
            s = summary(data, ["me", "agents", "automation"], split="2026-03-01")
            self.assertEqual(s["by_label"], {"me": 1, "agents": 2, "automation": 1})
            self.assertEqual(s["before"]["commits"], 1)
            self.assertEqual(s["after"]["commits"], 3)
            self.assertEqual(s["peak_day"]["date"], "2026-03-02")
            for svg in (weekly(data, ["me", "agents", "automation"], "w", split="2026-03-01", split_text="agents"),
                        heatmap(data, ["me", "agents", "automation"], "h"),
                        hours(data, ["me", "agents", "automation"], "hrs", notes={3: "backup"})):
                self.assertTrue(svg.startswith("<svg") and svg.rstrip().endswith("</svg>"))
                self.assertNotIn("demo", svg)                                    # no repo names leak


class Graph(unittest.TestCase):
    def test_example_spec(self):
        spec = json.loads((ROOT / "examples" / "agent-change.graph.json").read_text())
        svg = git_graph(spec)
        self.assertIn("re-review: clean", svg)
        self.assertTrue(svg.rstrip().endswith("</svg>"))


class Cli(unittest.TestCase):
    def test_help(self):
        r = subprocess.run([sys.executable, "-m", "commit_pulse", "--help"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("collect", r.stdout)


if __name__ == "__main__":
    unittest.main()
