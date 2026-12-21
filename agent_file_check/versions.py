"""Extract explicit runtime policies and compare conservative version intervals."""

import json
import os
import re
import stat
import tomllib
from functools import lru_cache
from pathlib import Path

_MAX_BYTES = 512 * 1024
_VERSION = r"[0-9]{1,3}(?:\.[0-9]{1,6}){0,2}(?:\.[xX*])?"
_TERM = rf"(?:>=|<=|==|~=|[=><^~])?\s*[vV]?{_VERSION}\+?"
_RANGE = rf"{_TERM}(?:(?:\s*,\s*|\s+)(?=[<>]){_TERM}){{0,3}}"
_POLICY = re.compile(
    r"(?<![\w./])(?P<runtime>node(?:\.js|js)?|\.net|dotnet|python|java|jdk|go(?:lang)?|rust)"
    r"(?:\b|(?=\d+\.\d))"
    r"(?:[ _-]+(?:sdk|version|sürümü|sürüm|runtime)){0,2}"
    r"\s*(?:[:@]|\bis\b)?\s*"
    r"(?P<min>at least\s+|en az\s+|minimum\s+)?"
    rf"(?P<version>{_RANGE})"
    r"(?![\w+]|\.(?=[\w*])|-(?=\w))",
    re.IGNORECASE,
)
_ALIASES = {
    ".net": "dotnet", "node.js": "node", "nodejs": "node", "jdk": "java", "golang": "go",
}
_SKIP_BEFORE = re.compile(
    r"\b(?:avoid|not|don't|never|no longer|do not|without|instead of|previously|"
    r"old|legacy|deprecated|formerly|unsupported|example|eski|örnek|önceden|"
    r"kullanılmayan|desteklenmeyen|eskiden|optional)\b[^,;.!?]{0,45}$"
    r"|\b(?:from|for example,|örneğin,)\s*$", re.I,
)
_SKIP_AFTER = re.compile(
    r"^\s*[(]?(?:\b(?:is\s+)?(?:unsupported|deprecated|obsolete|not supported|forbidden|"
    r"kullanma\w*|kullanılma\w*|desteklenm\w*|yerine|değil\w*|yasak)\b|['’](?:den|dan|ten|tan)\b)",
    re.I,
)
_MIN_SUFFIX = re.compile(
    r"^\s+(?:(?:or|and)\s+(?:above|higher|newer|later|greater)|"
    r"(?:ve|veya)\s+(?:üzeri\w*|üstü\w*|daha (?:yeni|yüksek)))\b", re.I,
)
_ALTERNATIVE = re.compile(
    r"\s*(?:\|\||[/,–-]|\b(?:or|to|through|veya|ya da|and|ve)\b)\s*"
    r"(?:[<>=^~]{1,2}\s*)?v?\d", re.I,
)
_OR = re.compile(r"\s*(?:or|/|\|\||veya|ya da)\s*", re.I)
_LIST = re.compile(r"\s*(?:and|ve|,)\s*", re.I)


def _runtime(match: re.Match[str]) -> str:
    name = match["runtime"].lower()
    return _ALIASES.get(name, name)


def _normalize(value: str) -> str | None:
    if len(value) > 128:
        return None
    value = value.strip().replace("≥", ">=").replace("≤", "<=")
    if not re.fullmatch(_RANGE, value):
        return None
    terms = []
    for term in re.split(r"\s*,\s*|\s+(?=[<>])", value):
        term = re.sub(r"\s+|[vV]", "", term).lower().replace("*", "x")
        if term.endswith("+"):
            if not term[0].isdigit():
                return None
            term = ">=" + term[:-1]
        terms.append(term)
    return ",".join(terms)


def extract_versions(text: str) -> list[tuple[str, str]]:
    """Read one instruction line, ignoring alternatives and negative or historical mentions."""
    line = re.sub(r"\s+", " ", text).replace("≥", ">=").replace("≤", "<=")
    line = line.replace("’", "'").replace("`", "").replace("**", "")
    result = []
    matches = list(_POLICY.finditer(line))
    alternatives = set()
    for i, (left, right) in enumerate(zip(matches, matches[1:])):
        between = line[left.end():right.start()]
        if _OR.fullmatch(between) or (_runtime(left) == _runtime(right) and _LIST.fullmatch(between)):
            alternatives.update((i, i + 1))
    for i, match in enumerate(matches):
        before = line[max(0, match.start() - 80):match.start()]
        after = line[match.end():match.end() + 80]
        if i in alternatives or _SKIP_BEFORE.search(before) or _SKIP_AFTER.match(after):
            continue
        version = _normalize(match["version"])
        if not version:
            continue
        if match["min"] or _MIN_SUFFIX.match(after) or re.search(r"\b(en az|at least|minimum)\s*$", before, re.I):
            if version[0].isdigit():
                version = ">=" + version
        elif _ALTERNATIVE.match(after):
            continue
        key = _runtime(match)
        if key == "go" and "." not in version:
            continue  # "go 2 steps" is not a version directive.
        result.append((key, version))
    return result


@lru_cache(maxsize=1024)
def _interval(value: str) -> tuple[tuple[int, ...], tuple[int, ...]] | None:
    """Return half-open bounds on stable numeric versions, or None if ambiguous."""
    normalized = _normalize(value)
    if not normalized:
        return None
    low, high = (0, 0, 0), (1000, 0, 0)
    for term in normalized.split(","):
        op = term.rstrip("0123456789.x")
        numbers = [int(p) for p in term[len(op):].removesuffix(".x").split(".")]
        n = len(numbers)
        if n > 3 or (n == 3 and term.endswith(".x")):
            return None
        base = tuple(numbers + [0] * (3 - n))

        def bump(index: int) -> tuple[int, ...]:
            return base[:index] + (base[index] + 1,) + (0,) * (2 - index)

        if op == "<":
            high = min(high, base)
        elif op == "<=":
            high = min(high, bump(n - 1))
        elif op in (">=", ">"):
            low = max(low, base if op == ">=" else bump(2))
        else:
            low = max(low, base)
            if op == "^":
                end = next((i for i, num in enumerate(numbers) if num), n - 1)
            elif op == "~=":
                end = max(0, n - 2)
            elif op == "~":
                end = min(1, n - 1)
            else:
                end = n - 1
            high = min(high, bump(end))
    return (low, high) if low < high else None


def incompatible(left: str, right: str) -> bool:
    """Report only disjoint supported ranges. Unknown policies do not imply a conflict."""
    a, b = _interval(left), _interval(right)
    return a is not None and b is not None and (a[1] <= b[0] or b[1] <= a[0])


def _read_manifest(path: Path) -> str:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
        return ""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            return ""
        content = stream.read(_MAX_BYTES + 1)
    return content.decode("utf-8-sig") if len(content) <= _MAX_BYTES else ""


_MANIFESTS = {
    ".nvmrc": ("node", "", ""),
    ".node-version": ("node", "", ""),
    ".python-version": ("python", "", ""),
    "global.json": ("dotnet", "sdk", "version"),
    "package.json": ("node", "engines", "node"),
    "pyproject.toml": ("python", "project", "requires-python"),
}


def project_versions(root: Path) -> list[tuple[str, str, int, str]]:
    """Read optional root-level manifests. Skip unreadable, invalid or ambiguous pins."""
    if root.is_symlink():
        return []
    result = []
    for name, (runtime, section, key) in _MANIFESTS.items():
        try:
            source = _read_manifest(root / name)
            if not source:
                continue
            if section:
                data = tomllib.loads(source) if name.endswith(".toml") else json.loads(source)
                value = data[section][key]
                if not isinstance(value, str):
                    continue
                pattern = rf'["\']?{re.escape(key)}["\']?\s*[:=]\s*["\']{re.escape(value)}["\']'
                location = re.search(pattern, source)
                if not location:
                    continue
                line = 1 + source.count("\n", 0, location.start())
            else:
                pins = [(i, row.partition("#")[0].strip()) for i, row in enumerate(source.splitlines(), 1)]
                active = [(i, val) for i, val in pins if val]
                if len(active) != 1:
                    continue
                line, value = active[0]
            version = _normalize(value)
            if version:
                result.append((runtime, version, line, name))
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            continue
    return result
