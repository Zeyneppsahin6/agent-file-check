"""Repository-local discovery. Conditional rules stay isolated from global ones."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

LIMIT = 512 * 1024
MAX_FILES = 128
FIXED = (
    "copilot-instructions.md", "AGENTS.md", "AGENTS.override.md", "CLAUDE.md", ".claude/CLAUDE.md",
    ".github/copilot-instructions.md", ".cursorrules",
)
RULE_TREES = (
    (".github/instructions", (".instructions.md",)),
    (".claude/rules", (".md",)),
    (".cursor/rules", (".mdc", ".md")),
)
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
META_KEY = re.compile(r"^([\w-]+)\s*:\s*(.*)$")


@dataclass
class Document:
    path: str
    lines: list[tuple[int, str]]
    scope: str
    inactive: bool = False


def plain(root: Path, name: str) -> bool:
    """Reject symlinks even on the way to a file."""
    cur = root
    for part in Path(name).parts:
        cur = cur / part
        if cur.is_symlink():
            return False
    return True


def discover(root: Path):
    for name in FIXED:
        if not plain(root, name) or (root / name).exists():
            yield name
    for parent, suffixes in RULE_TREES:
        if not plain(root, parent):
            yield parent
            continue
        if not (root / parent).is_dir():
            continue
        # Walk only dedicated rule folders, never the entire checkout.
        pending = [root / parent]
        seen = 0
        while pending:
            folder = pending.pop()
            for item in sorted(folder.iterdir(), reverse=True):
                if item.name.startswith(".") or item.name in {"node_modules", "__pycache__"}:
                    continue
                seen += 1
                if seen > 4096:
                    raise ValueError(f"Too many entries in {parent}.")
                if item.is_symlink():
                    yield item.relative_to(root).as_posix()
                elif item.is_dir():
                    pending.append(item)
                elif item.name.endswith(suffixes):
                    yield item.relative_to(root).as_posix()


def _metadata(rows: list[str]) -> tuple[dict[str, str], int]:
    """Conservative scalar front matter only. No YAML evaluation."""
    if not rows or rows[0].strip() != "---":
        return {}, 0
    meta = {}
    for n, s in enumerate(rows[1:], 1):
        if s.strip() == "---":
            return meta, n + 1
        match = META_KEY.match(s)
        if match:
            key, value = match.groups()
            meta[key.lower()] = value.strip().strip("\"'")
    return {}, 0


def _scope(path: str, meta: dict[str, str]) -> str:
    if path.startswith(".cursor/") and meta.get("alwaysapply", "").lower() != "true":
        return path
    if path.startswith(".claude/rules/") and "paths" in meta:
        return path
    if path.startswith(".github/instructions/") and meta.get("applyto") not in {"**", "**/*"}:
        return path
    return "global"


def parse(path: str, text: str) -> Document:
    rows = text.splitlines()
    meta, skip = _metadata(rows)
    doc = Document(path, [], _scope(path, meta),
                   path.startswith(".cursor/") and path.endswith(".md"))
    if path == "copilot-instructions.md":
        doc.scope = path
    comment = False
    fence = ""
    code = False
    for n, row in enumerate(rows[skip:], skip + 1):
        if len(row) > 4096:
            raise ValueError(f"Line {n} exceeds 4096 characters")
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{%d,}" % len(fence), row.strip()):
                fence = ""
                continue
            if not code or row.lstrip().startswith("#"):
                continue
        else:
            match = FENCE.match(row)
            if match and not comment:
                fence, lang = match.groups()
                code = lang.strip().lower() in {"sh", "shell", "bash", "console", "zsh", "powershell", "pwsh"}
                continue
            chunks = []
            while row:
                before, sep, tail = row.partition("-->" if comment else "<!--")
                if not comment:
                    chunks.append(before)
                if not sep:
                    break
                comment = not comment
                row = tail
            row = "".join(chunks)
        if row.strip():
            doc.lines.append((n, row))
    return doc


def load(root: Path) -> tuple[list[Document], list[tuple[str, str]]]:
    docs, problems = [], []
    total = 0
    for i, name in enumerate(discover(root)):
        if i >= MAX_FILES:
            raise ValueError(f"More than {MAX_FILES} instruction entries.")
        obj = root / name
        if not plain(root, name):
            problems.append((name, "Skipped a symbolic link in the instruction path."))
            continue
        try:
            if not obj.is_file() or obj.stat().st_size > LIMIT:
                raise ValueError("Expected a regular file up to 512 KiB")
            data = obj.read_bytes()
            if b"\x00" in data:
                raise ValueError("Binary instruction file")
            doc = parse(name, data.decode("utf-8-sig"))
            total += len(data)
            docs.append(doc)
        except (UnicodeError, OSError):
            problems.append((name, "Could not read a UTF-8 instruction file."))
        except ValueError as exc:
            problems.append((name, str(exc) + "."))
        if total > 4 * 1024 * 1024:
            raise ValueError("Combined instruction files exceed 4 MiB.")
    return docs, problems
