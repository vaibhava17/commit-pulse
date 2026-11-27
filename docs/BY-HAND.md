# Doing the same analysis by hand

No tool needed: `git log`, `sort`, `uniq` and a spreadsheet are enough. This is exactly what commit-pulse automates.

## 1. Get every commit in the period

For each repository (clone it, or `git fetch` an existing copy):

```bash
git -C path/to/repo log --since=2026-01-01 --until=2026-11-27 \
  --format='%aI|%an|%ae|%s' >> all-commits.txt
```

`%aI` is the author date with its offset, `%an` / `%ae` the author name and email, and `%s` the first line of the message.

## 2. See who commits

```bash
cut -d'|' -f2,3 all-commits.txt | sort | uniq -c | sort -rn
```

Decide which names or emails are you, which are your agents and which are automation. Agents committing through your
own account still show up with their **machine's** git name or email, so that is the signal to use.

## 3. Label and drop merges

In a spreadsheet: import `all-commits.txt` with `|` as the separator, and add a column **label** with a lookup on the
name (or `IF(REGEXMATCH(...))` on the message for backups and bots). Filter out messages starting with
`Merge pull request` or `Merge branch`, and count those separately as merges.

## 4. Count

- **Per week:** add a column `=ISOWEEKNUM(date)` and pivot week × label → count.
- **Per day:** pivot date × label. The heatmap is just this table coloured.
- **Per hour:** `=HOUR(date)` (convert to your timezone first), then pivot hour × label.
- **Before vs after:** split at the date things changed. For each side compute the weekly average, *including weeks
  with zero commits*, and count the weeks with none.

## 5. Chart

A stacked column chart of week × label is the main picture. Mark the date things changed with a vertical line. Quote
the peak day and the before/after averages exactly.

## Pitfalls

- `git log` on a clone sees only the branches you fetched. Use `--all` for every branch, or `HEAD` for the default
  branch (what GitHub's API shows).
- Squash merges made on github.com are authored by the PR author but committed by "GitHub": the PR branch tells you
  who did the work.
- Bots (`dependabot[bot]`, CI) are automation, not people.
- Timezones: compare hours in one zone, or the night shift turns into a day shift.
