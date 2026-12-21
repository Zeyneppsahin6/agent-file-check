"""Local links and static command references."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_file_check.refs import check_references


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        project = TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.manifest = self.root / "package.json"
        (self.root / "docs").mkdir()
        (self.root / "docs" / "Quick Start.md").touch()
        (self.root / "scripts").mkdir()
        (self.root / "scripts" / "test.py").touch()

    def scan(self, *lines, path="AGENTS.md"):
        return check_references(self.root, path, list(enumerate(lines, 1)))

    def codes(self, *lines, **kwargs):
        return [(rule, line) for rule, line, _, _ in self.scan(*lines, **kwargs)]

    def test_links_are_document_relative(self):
        self.assertEqual(self.codes(
            '[Guide](Quick%20Start.md?view=1#install "Instructions")',
            '[Guide](<Quick Start.md>)',
            '[Scripts](../scripts/)',
            '![Missing](img/test.png)',
            path="docs/CLAUDE.md",
        ), [("AC201", 4)])

    def test_external_links_and_literals_are_ignored(self):
        self.assertEqual(self.scan(
            '[site](https://example.com/a) [cdn](//example.org/assets)',
            '[contact](mailto:a@b.com) [anchor](#faq) [editor](vscode:abc)',
            'Example: `[file](unknown/path)`, @name and bob@example.com.',
            'Use @types/node and read [template](build/${target}/path).',
            '[dynamic](<path/to/...>) and [empty]()',
        ), [])

    def test_imports_and_duplicate_messages(self):
        self.assertEqual(self.codes(
            'See @../scripts/test.py and @style.md.',
            '@another.md @another.md',
            path="docs/CLAUDE.md",
        ), [("AC201", 1), ("AC201", 2)])

    def test_commands_are_root_relative(self):
        self.assertEqual(self.codes(
            'Run `python scripts/test.py` now.',
            '1. $ python3.12 scripts/missing.py',
            '- ./scripts/check.sh',
            'Try `node "scripts/check file.mjs"` and `uv run python scripts/test.py`.',
            path="docs/CLAUDE.md",
        ), [("AC201", 2), ("AC201", 3), ("AC201", 4)])

    def test_ambiguous_commands_are_ignored(self):
        self.assertEqual(self.scan(
            'python -m pytest', 'python -c "print(1)"', 'python ${DIR}/run.py',
            'python scripts/<name>.py', 'python "unterminated.py',
            'npm run <name>', 'pnpm run $TASK', 'yarn run lint --if-present',
            'npm run test -w subfolder', 'echo npm run missing',
            '# npm run missing', 'node --version', 'node app/*.js',
        ), [])

    def test_missing_script_and_untrusted_input(self):
        self.manifest.write_text('{"scripts":{"build":"echo ignored"}}')
        rows = self.scan(
            'npm run build', 'pnpm run test:ci --token SECRET',
            'Try `yarn run lint`.', '[x](absent.txt?token=SECRET)',
        )
        self.assertEqual([(r[0], r[1]) for r in rows], [
            ("AC202", 2), ("AC202", 3), ("AC201", 4)])
        self.assertNotIn("SECRET", str(rows))
        self.assertIn("test:ci", rows[0][2])

    def test_missing_or_malformed_manifest_reports_once(self):
        for content in (None, '{', '[]', '{"scripts":[]}', '{"scripts":{"check":42}}',
                        ' ' * (512 * 1024) + '{}'):
            with self.subTest(size=len(content) if content else None):
                if content is not None:
                    self.manifest.write_text(content)
                self.assertEqual(self.codes("npm run test", "yarn run build"), [("AC204", 1)])

    def test_manifest_is_optional(self):
        self.manifest.write_bytes(b"\xff")
        self.assertEqual(self.scan("Use npm for package management."), [])
        self.assertEqual(self.codes("npm run check"), [("AC204", 1)])
        self.manifest.write_text('{}')
        self.assertEqual(self.codes("pnpm run check"), [("AC202", 1)])

    def test_absolute_and_external_paths_are_never_resolved(self):
        self.assertEqual(self.codes(
            '[outside](../../private.md)', '[absolute](/other/root)',
            '[encoded](%2e%2e/secret)', '@../secret.md',
            '[windows](C:/outside)', '[encoded](docs/%2e%2e%5c%2e%2e%5csecret)',
        ), [("AC203", n) for n in range(1, 7)])

    def test_symlinks_are_not_followed(self):
        try:
            (self.root / "alias").symlink_to(self.root / "scripts", target_is_directory=True)
            self.manifest.symlink_to(self.root / "scripts/test.py")
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertEqual(self.codes(
            "python alias/test.py", "[guide](alias/../guide)", "npm run hello",
        ), [("AC203", 1), ("AC203", 2), ("AC204", 3)])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_special_files_are_not_read(self):
        os.mkfifo(self.manifest)
        self.assertEqual(self.codes("[file](package.json)", "npm run start"),
                         [("AC203", 1), ("AC204", 2)])

    def test_never_runs_a_script(self):
        marker = self.root / "marker"
        (self.root / "scripts" / "test.py").write_text(f"open({str(marker)!r}, 'w').close()")
        self.assertEqual(self.scan("python scripts/test.py"), [])
        self.assertFalse(marker.exists())

    def test_make_targets_include_phony_and_shared_rules(self):
        (self.root / "Makefile").write_text(
            "PYTHON := python3\n.PHONY: help lint\n"
            "build test: prepare # comment\n\t@echo 'unused: nope'\n"
            "prepare::\n\t@echo starting\n"
        )
        self.assertEqual(self.codes(
            "make build", "- make test", "Run `make lint`.", "make prepare",
            "$ make help", "make unused", "Try `make verify`.", "make Makefile",
        ), [("AC205", 6), ("AC205", 7)])

    def test_makefile_precedence(self):
        (self.root / "Makefile").write_text("old:\n")
        (self.root / "GNUmakefile").write_text("new:\n")
        self.assertEqual(self.codes("make old", "make new"), [("AC205", 1)])

    def test_missing_or_invalid_makefile_once_per_document(self):
        for content in (None, b"\xff", b"x\x00y", b" " * (512 * 1024 + 1)):
            if content is not None:
                (self.root / "Makefile").write_bytes(content)
            self.assertEqual(self.codes("make build", "Run `make test`."), [("AC206", 1)])

    def test_dynamic_makefiles_are_skipped(self):
        for raw in ("-include shared.mk", "include targets.mk", "test-%:", "$(TARGET):",
                    ".DEFAULT:", "$(eval $(call build,tests))", "ifneq (a,b)"):
            with self.subTest(raw=raw):
                (self.root / "Makefile").write_text(raw + "\nlocal:\n")
                self.assertEqual(self.scan("make check"), [])

    def test_ambiguous_make_commands_are_skipped(self):
        self.assertEqual(self.scan(
            "make -C app build", "make all -f other.mk", "make $TARGET",
            "make check BUILD=1", "make build && make test", "make sure to commit",
            "Run `make <command>`", "make foo/bar", "make", "make -j 4",
        ), [])

    def test_ignored_inline_commands(self):
        self.assertEqual(self.scan(
            "Do not run `npm run stale`.", "Never use `python old.py`.",
            "Avoid `make docs`.", "# `make example`", "// `make demo`",
            "`make docs` kullanmayın.", "`make old` is deprecated.",
        ), [])
        self.assertEqual(self.codes("Never run `make old`. Run `make check`."), [("AC206", 1)])

    def test_makefile_symlink_never_read(self):
        try:
            (self.root / "Makefile").symlink_to(self.root / "scripts/test.py")
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertEqual(self.codes("make sync"), [("AC206", 1)])

    def test_make_recipes_are_not_invoked(self):
        marker = self.root / "marker"
        (self.root / "Makefile").write_text(f"lint:\n\ttouch '{marker}'\n")
        self.assertEqual(self.scan("make lint"), [])
        self.assertFalse(marker.exists())
