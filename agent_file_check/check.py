"""Combine findings in a stable, checkout-independent format."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re

from . import __version__, inputs, policies, refs, versions

LEVELS = ("error", "warning", "info")
NAMES = {"node": "Node.js", "dotnet": ".NET", "python": "Python", "go": "Go",
         "java": "Java", "rust": "Rust", "manager": "package manager"}
REF_LEVELS = {"AC201": "error", "AC202": "error", "AC203": "warning", "AC204": "warning",
              "AC205": "error", "AC206": "warning"}


@dataclass(frozen=True)
class Fact:
    key: str
    value: str
    path: str
    line: int

    @property
    def location(self):
        return (self.path, self.line)


def policy_inputs(doc: inputs.Document):
    for line, text in doc.lines:
        for key, value in versions.extract_versions(text):
            yield Fact(key, value, doc.path, line)
        manager = policies.manager(text)
        if manager:
            yield Fact("manager", manager, doc.path, line)


def _related(locations):
    return [{"path": p, "line": n} for p, n in locations]


def _clean(text: str) -> str:
    # One line per diagnostic even for paths with terminal/control characters.
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]", "?", text)


def scan(directory: str | Path) -> dict:
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Choose a repository directory.")
    docs, problems = inputs.load(root)
    if not docs and not problems:
        raise ValueError("No supported instruction files here. Pass the repository root.")
    found = []

    def add(rule, level, path, line, message, hint, related=()):
        if len(found) >= 2000:
            raise ValueError("More than 2000 findings. Check a smaller set of instructions.")
        found.append(dict(rule=rule, level=level, path=_clean(path), line=line,
                          message=_clean(message), hint=_clean(hint),
                          related=_related([(_clean(p), n) for p, n in related])))

    unreadable = set()
    for path, msg in problems:
        # A linked parent (e.g. .claude) can hide several candidates.
        # Report it once and avoid claiming to have read any child.
        if "symbolic link" in msg:
            target = root
            for part in Path(path).parts:
                target = target / part
                if target.is_symlink():
                    path = target.relative_to(root).as_posix()
                    break
        if path not in unreadable:
            add("AC001", "error", path, 1, msg, "Use a readable UTF-8 file within the project.")
            unreadable.add(path)
    paths = {d.path for d in docs}
    override = any(d.path == "AGENTS.override.md" and d.lines for d in docs)
    if override and "AGENTS.md" in paths:
        add("AC302", "info", "AGENTS.md", 1, "Codex gives the root override priority.",
            "Check which instructions other tools still read from AGENTS.md.", [("AGENTS.override.md", 1)])

    signals = [Fact(key, value, path, line)
               for key, value, line, path in versions.project_versions(root)]
    lockfiles = policies.locks(root)
    explicit = policies.manager_file(root)
    if explicit:
        signals.append(Fact("manager", *explicit))
    elif len(set(lockfiles.values())) == 1:
        lock = next(iter(lockfiles))
        signals.append(Fact("manager", lockfiles[lock], lock, 1))
    if len(set(lockfiles.values())) > 1 or (explicit and any(x != explicit[0] for x in lockfiles.values())):
        locs = ([("package.json", explicit[2])] if explicit else []) + [(f, 1) for f in lockfiles]
        add("AC105", "warning", *locs[0], "Root package-manager files disagree.",
            "Check which lockfiles are intentional before changing them.", locs[1:])

    groups = defaultdict(dict)
    forbidden = {}
    for doc in sorted(docs, key=lambda d: d.path):
        if doc.inactive:
            add("AC301", "warning", doc.path, 1, "Cursor project rule uses a .md extension.",
                "Convert it to a .mdc rule and set its scope.")
            continue
        if not doc.lines:
            add("AC303", "info", doc.path, 1, "No instruction text to check.",
                "Verify that this file contains the guidance you want to share.")
        if doc.path == "copilot-instructions.md":
            add("AC305", "warning", doc.path, 1, "Copilot instructions are outside .github.",
                "Check this file before moving it to .github/copilot-instructions.md.")
        elif doc.scope != "global":
            add("AC304", "info", doc.path, 1, "Conditional rule checked separately.",
                "Cross-file comparisons are skipped for scoped or manually activated rules.")
        for rule, line, msg, hint in refs.check_references(root, doc.path, doc.lines):
            add(rule, REF_LEVELS[rule], doc.path, line, msg, hint)
        scope = doc.path if override and doc.path == "AGENTS.md" else doc.scope
        for line, text in doc.lines:
            for name in policies.banned_managers(text):
                forbidden.setdefault((scope, name), (doc.path, line))
        for fact in policy_inputs(doc):
            # Retain only first occurrence of each requirement per file.
            groups[(scope, fact.key)].setdefault((fact.path, fact.value), fact)

    for (scope, key), bucket in groups.items():
        label = NAMES.get(key, key)
        if len(bucket) > 512:
            raise ValueError(f"Too many distinct requirements for {label}.")
        seen = []
        for fact in bucket.values():
            def mismatch(other):
                if key == "manager":
                    return other.value != fact.value
                return versions.incompatible(other.value, fact.value)

            banned = forbidden.get((scope, fact.value))
            if key == "manager" and banned:
                add("AC106", "error", *fact.location,
                    f"{fact.value} is both required and forbidden.",
                    "Pick one package manager and remove the conflicting prohibition.", [banned])
            other = next((x for x in seen if mismatch(x)), None)
            if other:
                add("AC103" if key == "manager" else "AC101", "error", *fact.location,
                    f"Conflicting {label} requirements: {fact.value} vs {other.value}.",
                    "Align these instructions or put target-specific rules in separate scopes.",
                    [other.location])
            seen.append(fact)
            for signal in signals:
                if signal.key != key or not mismatch(signal):
                    continue
                add("AC104" if key == "manager" else "AC102", "warning", *fact.location,
                    f"Requested {label} {fact.value} differs from project setting {signal.value}.",
                    "Confirm the intended development environment and update the stale value.",
                    [signal.location])

    found.sort(key=lambda f: (LEVELS.index(f["level"]), f["path"], f["line"], f["rule"], f["message"]))
    manifests = sorted({s.path for s in signals} | set(lockfiles))
    if not (root / "package.json").is_symlink() and (root / "package.json").is_file():
        manifests = sorted(set(manifests) | {"package.json"})
    if any(re.search(r"\bmake\s", row) for doc in docs for _, row in doc.lines):
        for candidate in ("GNUmakefile", "makefile", "Makefile"):
            path = root / candidate
            if path.is_symlink():
                break
            if path.is_file():
                # Keep accurate file spelling on case-insensitive filesystems.
                actual = next((p.name for p in root.iterdir() if p.name.lower() == candidate.lower()
                               and not p.is_symlink() and p.samefile(path)), candidate)
                manifests.append(actual)
                break
    return {
        "version": __version__, "files": sorted(_clean(p) for p in paths),
        "manifests": manifests,
        "summary": {level: sum(f["level"] == level for f in found) for level in LEVELS},
        "findings": found,
    }
