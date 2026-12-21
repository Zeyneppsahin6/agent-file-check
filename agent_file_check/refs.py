"""Check explicit local references without running any project code."""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

Finding = tuple[str, int, str, str]

# Match inline destinations only. Ignore optional titles and preserve angle-
# bracketed paths that contain spaces. A path may contain a pair of parentheses.
_LINK = re.compile(
    r'\]\(\s*(?:<([^<>]+)>|((?:[^()\s]|\([^()\s]*\))+))'
    r'''(?:\s+(?:"[^"]*"|'[^']*'|\([^()]*\)))?\s*\)'''
)
_IMPORT = re.compile(r"(?<!\S)@([^\s`'\")\]]+)")
_CODE = re.compile(r"(?<!`)`([^`]+)`(?!`)")
_PROMPT = re.compile(r"^\s*(?:(?:[-*+] |\d+[.)] )\s*)?(?:\$\s+)?")
_INTERPRETER = re.compile(r"(?:python(?:\d+(?:\.\d+)?)?|bash|sh|zsh|node|ruby|php)")
_MAX_MANIFEST = 512 * 1024
_NEGATION = re.compile(
    r"\b(?:never|avoid|do not|don['’]t|instead of|rather than|deprecated|obsolete|"
    r"skip|not|no longer|eski|sakın|asla)\b[^.;!?]{0,50}$", re.I,
)
_NEGATED_SUFFIX = re.compile(
    r"^\s*(?:kullanma\w*|çalıştırma\w*|yerine|is (?:obsolete|deprecated|forbidden))\b", re.I,
)
_TARGET = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}")


def _path_status(root: Path, raw: str, base: PurePosixPath, *, file_only: bool) -> str:
    """Inspect each component before descending, including those before '..'."""
    path = base / raw
    # A Windows drive or separator can rebase a pathlib join on Windows even
    # when a POSIX parser sees a single relative component.
    if (path.is_absolute() or raw.startswith("~")
            or any("\\" in p or re.match(r"^[a-zA-Z]:", p) for p in path.parts)):
        return "outside"
    current = root
    try:
        if root.is_symlink():
            return "outside"
        for part in path.parts:
            if part == "..":
                if current == root:
                    return "outside"
                current = current.parent
                continue
            current /= part
            mode = current.lstat().st_mode
            if stat.S_ISLNK(mode):
                return "outside"
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                return "outside"
        if file_only and not current.is_file():
            return "missing"
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except (OSError, ValueError):
        return "outside"
    return "ok"


def _read_manifest(root: Path, name: str) -> str:
    """Bound input and reject symlinks and special files before parsing."""
    manifest = root / name
    if root.is_symlink():
        raise ValueError("Untrusted root")
    info = manifest.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_MANIFEST:
        raise ValueError("Unsupported manifest")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(manifest, flags), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("Unsupported file type")
        raw = source.read(_MAX_MANIFEST + 1)
    if len(raw) > _MAX_MANIFEST or b"\x00" in raw:
        raise ValueError("Invalid manifest")
    return raw.decode("utf-8-sig")


def _scripts(root: Path) -> set[str] | None:
    try:
        data = json.loads(_read_manifest(root, "package.json"))
        scripts = data.get("scripts", {}) if isinstance(data, dict) else None
        if isinstance(scripts, dict) and all(isinstance(s, str) for s in scripts.values()):
            return set(scripts)
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _make_targets(root: Path) -> set[str] | None:
    """Collect literal goals. Return None if the build can define goals dynamically.

    Missing and unreadable inputs raise separately so the caller can report them
    once per document. Do not load includes or expand variables.
    """
    for filename in ("GNUmakefile", "makefile", "Makefile"):
        try:
            content = _read_manifest(root, filename)
            break
        except FileNotFoundError:
            continue
    else:
        raise FileNotFoundError("No root makefile")

    targets = set()
    for raw in content.splitlines():
        if raw.startswith("\t"):
            continue  # recipes never declare targets
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        if line.endswith("\\") or line.startswith((".RECIPEPREFIX", ".DEFAULT:", "VPATH")):
            return None
        if re.match(r"^(?:export\s+)?[\w.-]+\s*(?::+|[+?!])?=", line):
            continue
        names, colon, deps = line.partition(":")
        # Unknown statements (includes, conditionals, eval, define) and pattern
        # rules can introduce arbitrary targets beyond the literal declarations.
        if not colon or not names or any(c in names for c in "$%*?[\\("):
            return None
        if names.strip() == ".PHONY":
            targets.update(deps.split(";", 1)[0].split())
        else:
            targets.update(names.split())
    return targets


def _command(raw: str) -> tuple[str, str] | None:
    """Recognize a small shell subset at the start of a line or code span."""
    raw = _PROMPT.sub("", raw, count=1)
    if not raw.startswith(("python", "bash ", "sh ", "zsh ", "node ", "ruby ", "php ",
                           "npm ", "pnpm ", "yarn ", "./", "../", "uv run ", "make ")):
        return None
    try:
        words = shlex.split(raw, comments=True)
    except ValueError:
        return None
    if words[:2] == ["uv", "run"]:
        words = words[2:]
    if not words:
        return None
    first = words[0]
    if first == "make" and len(words) == 2 and _TARGET.fullmatch(words[1]):
        return "make", words[1]
    if first in {"npm", "pnpm", "yarn"}:
        if len(words) < 3 or words[1] not in {"run", "run-script"}:
            return None
        if any(w.startswith(("--if-present", "--workspace", "--prefix", "--filter",
                             "--dir", "-w", "-C", "-F")) for w in words[3:]):
            return None
        if re.fullmatch(r"[\w][\w.:-]{0,95}", words[2]):
            return "script", words[2]
    if first.startswith(("./", "../")) and not first.endswith("/"):
        return "file", first
    if len(words) > 1 and _INTERPRETER.fullmatch(first):
        candidate = words[1]
        if not candidate.startswith("-") and re.search(r"\.(py|sh|bash|zsh|[cm]?js|ts|rb|php)$", candidate):
            return "file", candidate
    return None


def _label(value: str) -> str:
    # Do not echo command arguments, query strings, or other untrusted prose.
    if re.fullmatch(r"[\w .:/@+-]{1,120}", value):
        return f" '{value}'"
    return ""


def check_references(root: Path, path: str, lines: list[tuple[int, str]]) -> list[Finding]:
    """Resolve links/imports relative to the document and commands at repo root."""
    findings: list[Finding] = []
    parent = PurePosixPath(path).parent
    scripts: set[str] | None = None
    checked_manifest = False
    make_targets: set[str] | None = None
    checked_make = False

    def check_path(num: int, target: str, kind: str) -> None:
        if kind == "link":
            target = target.split("#", 1)[0].split("?", 1)[0]
            if target.startswith("//") or re.match(r"^[a-zA-Z][\w+.-]+:", target):
                return
            target = unquote(target)
        if (not target or any(char in target for char in "$*{}[]<>|`\n\r\x00")
                or "..." in target or "://" in target):
            return
        base = PurePosixPath(".") if kind == "command" else parent
        result = _path_status(root, target, base, file_only=kind != "link")
        if result == "missing":
            hint = "the repository root" if kind == "command" else "this instruction file"
            findings.append(("AC201", num, f"Missing {kind} target{_label(target)}.",
                             f"Check the path relative to {hint} or remove the stale reference."))
        elif result == "outside":
            findings.append(("AC203", num, f"Cannot verify {kind} target within the repository.",
                             "Use a readable local path without symbolic links."))

    for num, line in lines:
        plain = _CODE.sub(" ", line)
        for link in _LINK.finditer(plain):
            check_path(num, link[1] or link[2], "link")
        for match in _IMPORT.finditer(plain):
            token = match[1].rstrip(".,;:!?")
            if re.search(r"\.[\w-]{1,12}$", token) and not token.startswith("@"):
                check_path(num, token, "import")
        if plain.lstrip().startswith(("#", "//")):
            continue
        commands = [plain]
        for span in _CODE.finditer(line):
            if (_NEGATION.search(line[:span.start()])
                    or _NEGATED_SUFFIX.match(line[span.end():])):
                continue
            commands.append(span[1])
        for raw in commands:
            command = _command(raw)
            if command is None:
                continue
            kind, name = command
            if kind == "make":
                if not checked_make:
                    checked_make = True
                    try:
                        make_targets = _make_targets(root)
                    except (OSError, ValueError):
                        findings.append(("AC206", num, "Cannot verify targets in a root Makefile.",
                                         "Check for a readable GNUmakefile, makefile or Makefile up to 512 KiB."))
                if (make_targets is not None and name not in make_targets
                        and _path_status(root, name, PurePosixPath("."), file_only=False) == "missing"):
                    findings.append(("AC205", num, f"Missing Make target{_label(name)}.",
                                     "Update the command or define this target in the root Makefile."))
                continue
            if kind == "file":
                check_path(num, name, "command")
                continue
            if not checked_manifest:
                scripts = _scripts(root)
                checked_manifest = True
                if scripts is None:
                    findings.append(("AC204", num, "Cannot verify scripts in root package.json.",
                                     "Check that the root manifest is valid, readable and at most 512 KiB."))
            if scripts is not None and name not in scripts:
                findings.append(("AC202", num, f"Missing package.json script{_label(name)}.",
                                 "Update the command or define this script in the root manifest."))
    return list(dict.fromkeys(findings))
