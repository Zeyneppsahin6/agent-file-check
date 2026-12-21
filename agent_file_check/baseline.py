"""Subtract a previous Agent File Check JSON report from a fresh scan."""

from collections import Counter
import json
import os
from pathlib import Path
import stat

from .check import LEVELS

_MAX_BYTES = 8 * 1024 * 1024
_MAX_FINDINGS = 2000


def _read_bytes(path: Path) -> bytes:
    """Read a bounded regular file, rejecting linked path components."""
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("Baseline path must not contain symbolic links.")
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Baseline must be a regular file.")
        if info.st_size > _MAX_BYTES:
            raise ValueError("Baseline exceeds 8 MiB.")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            current = os.fstat(stream.fileno())
            if not stat.S_ISREG(current.st_mode) or not os.path.samestat(info, current):
                raise ValueError("Baseline changed on disk. Try again.")
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError("Baseline exceeds 8 MiB.")
        return raw
    except OSError as exc:
        raise ValueError("Cannot read baseline. Check the file path and permissions.") from exc


def _key(item: dict) -> tuple:
    fields = ("rule", "level", "path", "message")
    if (not isinstance(item, dict)
            or not all(isinstance(item.get(k), str) and item[k] for k in fields)
            or item["level"] not in LEVELS):
        raise ValueError("Invalid baseline finding. Expected a rule, level, path and message.")
    related = item.get("related", [])
    if not isinstance(related, list) or not all(
        isinstance(loc, dict) and isinstance(loc.get("path"), str) and loc["path"]
        for loc in related
    ):
        raise ValueError("Invalid baseline finding. Expected a list of related file locations.")
    return (item["rule"], item["level"], item["path"], item["message"],
            tuple(sorted(loc["path"] for loc in related)))


def apply_baseline(report: dict, path: Path) -> dict:
    """Return new findings in scan order without mutating the current report.

    Match each previous finding at most once. Line numbers, hints and the order
    of related locations can change without creating a new finding. Unmatched
    counts old findings absent from this scan. Paths in the JSON are data only.
    """
    raw = _read_bytes(path)
    try:
        baseline = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Baseline must be a UTF-8 JSON report from Agent File Check.") from exc
    if not isinstance(baseline, dict) or not isinstance(baseline.get("findings"), list):
        raise ValueError("Expected a JSON report with a findings list. Generate it with -f json.")
    previous = baseline["findings"]
    if len(previous) > _MAX_FINDINGS:
        raise ValueError("Baseline exceeds 2000 findings.")
    counts = Counter(_key(item) for item in previous)
    new = []
    for item in report["findings"]:
        key = _key(item)
        if counts[key]:
            counts[key] -= 1
        else:
            new.append(item)
    matched = len(report["findings"]) - len(new)
    summary = {level: sum(item["level"] == level for item in new) for level in LEVELS}
    return {
        **report,
        "findings": new,
        "summary": summary,
        "baseline": {"matched": matched, "unmatched": len(previous) - matched},
    }
