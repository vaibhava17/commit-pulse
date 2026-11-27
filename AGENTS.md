# AGENTS.md: using commit-pulse as an AI agent

You are helping a person measure who writes their commits. Do this, in order, and **report numbers only from the
tool's output**: never estimate or round up ("~100 a day" when the peak was 97 is wrong).

## 1. Find the identities (before writing any rule)

GitHub mode: ask for the GitHub user or org, the period (`since`, `until`) and their timezone. Then list who commits:

```bash
gh api "repos/<owner>/<repo>/commits?since=<since>T00:00:00Z&per_page=100" --paginate \
  --jq '.[] | .commit.author.name + " <" + .commit.author.email + ">"' | sort | uniq -c | sort -rn
```

Local mode: `git -C <repo> log --since=<since> --format='%an <%ae>' | sort | uniq -c | sort -rn`.

Ask the person which identities are **them**, which are **agents** (a server, a bot account, a CI identity) and which
are **automation** (backups, dependency bumps, scheduled batches). Agents often commit through the person's own GitHub
account, so the *git name or email* on the commit is the signal, not the GitHub login. If two kinds of work share one
identity, look for a message pattern (`message_regex`), or say plainly that you can't separate them.

## 2. Write `pulse.json`

Start from `examples/pulse.example.json`. Put the most specific rules first (automation message patterns before the
agent identity, because a backup made by the agent machine is automation). Keep `default_label: "other"`, which covers
collaborators and anything unmatched and stays out of the charts.

## 3. Collect, check, then chart

```bash
python3 -m commit_pulse collect --config pulse.json -o commits.json
python3 -m commit_pulse stats commits.json --split <date the change happened>
```

Check the split before drawing anything:

- If `other` is large in `stats --json` → `by_label`, an identity is probably missing a rule. Find it (step 1) and fix
  the rules, don't ignore it.
- If the before/after story looks wrong, check `since`, `timezone` and whether the repositories are complete.

Then draw:

```bash
python3 -m commit_pulse charts commits.json -o charts --split <date> --split-text "<what changed> →"
```

Look at the SVGs (render them, or open them in a browser) before you hand them over: overlapping labels and empty
charts are your job to catch.

## 4. Write it up honestly

- Quote the exact figures: totals, shares, the peak day (date, commits, number of repositories), merges, and
  before/after weekly averages.
- Say what was counted: default branches only, merges excluded, collaborators excluded, and the timezone.
- **Privacy:** never publish private repository names. The tool hashes them by default; don't pass
  `--keep-repo-names` for anything public.
- Commit counts measure activity, not value. Pair them with something that is: merged and verified changes, or
  issues closed.

## The workflow diagram (optional)

`commit_pulse graph spec.json` draws lanes (main, branches, review) and nodes from a JSON spec. Copy
`examples/agent-change.graph.json` and describe the person's real flow. Keep node x positions at least 60 px apart,
or the labels collide.
