"""Extract explicit package-manager requirements and project signals."""
import json
import re
from pathlib import Path

from .inputs import LIMIT

_NAME = r"(?:yarn|npm|pnpm|bun)"
_DIRECTIVE = re.compile(
    rf"\b(?:use|always use|only use|require|install (?:packages|dependencies) (?:with|using)|"
    rf"package manager(?: is)?\s*[:=]?)\s+({_NAME})\b"
    rf"|\b({_NAME})\b\s+(?:only\b|is required\b|kullan\w*\b|zorunlu\b)", re.I
)
_EXCLUDE = re.compile(r"\b(?:never|don[’']t|not|avoid|previously|previous|formerly|old|"
                      r"legacy|might|could|example|if|optional|kullanma\w*|eskiden|örnek)\b", re.I)
_LOCKS = {
    "yarn.lock": "yarn", "package-lock.json": "npm", "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm", "bun.lock": "bun", "bun.lockb": "bun",
}


def manager(text: str) -> str | None:
    text = re.sub(r"[`*_]", "", text)
    text = re.split(r"\b(?:instead of|rather than|yerine asla)\b|[,;]\s*(?:not|never|avoid|do not|don't)\b",
                    text, maxsplit=1, flags=re.I)[0]
    match = _DIRECTIVE.search(text)
    if not match or _EXCLUDE.search(text):
        return None
    if len(set(re.findall(rf"\b{_NAME}\b", text.lower()))) != 1:
        return None
    return next(x.lower() for x in match.groups() if x)


def manager_file(root: Path) -> tuple[str, str, int] | None:
    p = root / "package.json"
    if p.is_symlink() or not p.is_file() or p.stat().st_size > LIMIT:
        return None
    try:
        raw = p.read_text(encoding="utf-8-sig")
        package = json.loads(raw)
    except (OSError, ValueError, RecursionError):
        return None
    name = package.get("packageManager") if isinstance(package, dict) else None
    if not isinstance(name, str):
        return None
    tool = name.partition("@")[0]
    if not re.fullmatch(_NAME, tool):
        return None
    line = next((i for i, s in enumerate(raw.splitlines(), 1) if '"packageManager"' in s), 1)
    return tool, "package.json", line


def locks(root: Path) -> dict[str, str]:
    return {name: tool for name, tool in _LOCKS.items()
            if not (root / name).is_symlink() and (root / name).is_file()}


_BAN = re.compile(
    rf"\b(?:never use|do not use|don['’]t use)\s+({_NAME})\b|"
    rf"\b({_NAME})\s+(?:kullanma(?:yın|yınız)?|yasak)\b", re.I
)


def banned_managers(text: str) -> set[str]:
    """Only explicit bans count. An optional suggestion is insufficient."""
    clean = re.sub(r"[`*_]", "", text)
    if re.search(r"\b(if|when|unless|example|eğer|örnek)\b", clean, re.I):
        return set()
    return {next(x.lower() for x in m.groups() if x) for m in _BAN.finditer(clean)}
