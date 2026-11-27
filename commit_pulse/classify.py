"""Rule-based commit classification.

A rule matches on any combination of author name, author email, committer name and the first line of the message.
All given fields must match (AND); the first matching rule wins. Name/email lists match case-insensitively and exactly;
`*_regex` fields are Python regexes searched case-insensitively.

    {"label": "agents", "author_name": ["ci-bot", "my-agent"]}
    {"label": "automation", "message_regex": "^(nightly backup|daily batch:)"}
    {"label": "me", "author_email_regex": "@mycompany\\.com$"}
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MERGE_RX = re.compile(r"^Merge (pull request #\d+|branch |remote-tracking branch )", re.I)
LIST_FIELDS = ("author_name", "author_email", "committer_name")
REGEX_FIELDS = ("author_name_regex", "author_email_regex", "committer_name_regex", "message_regex")


@dataclass
class Rule:
    label: str
    lists: dict[str, set[str]] = field(default_factory=dict)
    regexes: dict[str, re.Pattern] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Rule":
        if "label" not in d:
            raise ValueError(f"rule without a label: {d}")
        lists = {k: {str(v).strip().lower() for v in (d[k] if isinstance(d[k], list) else [d[k]])}
                 for k in LIST_FIELDS if k in d}
        regexes = {k: re.compile(d[k], re.I) for k in REGEX_FIELDS if k in d}
        unknown = set(d) - set(LIST_FIELDS) - set(REGEX_FIELDS) - {"label", "comment"}
        if unknown:
            raise ValueError(f"unknown rule field(s) {sorted(unknown)} in {d}")
        if not lists and not regexes:
            raise ValueError(f"rule matches nothing (no fields): {d}")
        return cls(d["label"], lists, regexes)

    def matches(self, c: dict[str, str]) -> bool:
        for k, allowed in self.lists.items():
            if (c.get(k) or "").strip().lower() not in allowed:
                return False
        for k, rx in self.regexes.items():
            src = "message" if k == "message_regex" else k[: -len("_regex")]
            if not rx.search(c.get(src) or ""):
                return False
        return True


class Classifier:
    def __init__(self, rules: list[dict[str, Any]], default_label: str = "other", merges: str = "merge"):
        self.rules = [Rule.from_dict(r) for r in rules]
        self.default = default_label
        self.merges = merges            # label for merge commits ("merge"), or "" to classify them like any commit

    def label(self, c: dict[str, str]) -> str:
        first = (c.get("message") or "").split("\n", 1)[0]
        c = {**c, "message": first}
        if self.merges and MERGE_RX.match(first):
            return self.merges
        for r in self.rules:
            if r.matches(c):
                return r.label
        return self.default
