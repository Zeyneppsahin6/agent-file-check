"""End-to-end scans use disposable, synthetic repositories only."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from agent_file_check.check import scan
from agent_file_check.cli import main


class ScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, filename, content):
        dest = self.root / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    def rules(self):
        return [item["rule"] for item in scan(self.root)["findings"]]

    def run_tool(self, *args):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main([str(self.root), *args])
        return code, output.getvalue(), errors.getvalue()

    def test_reproducible_examples(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        self.assertEqual(scan(examples / "clean")["findings"], [])
        result = scan(examples / "conflict")
        self.assertEqual(result["summary"], {"error": 5, "warning": 2, "info": 0})
        self.assertEqual(result, scan(examples / "conflict"))

    def test_pair_locations_and_turkish(self):
        self.put("AGENTS.md", "# Güncel\n\n.NET 8 kullanın")
        self.put("CLAUDE.md", "# Setup\nUse .NET 9")
        finding, = scan(self.root)["findings"]
        self.assertEqual(finding["rule"], "AC101")
        self.assertEqual((finding["path"], finding["line"]), ("CLAUDE.md", 2))
        self.assertEqual(finding["related"], [{"path": "AGENTS.md", "line": 3}])

    def test_comment_and_fenced_sample(self):
        self.put("AGENTS.md", "Use Python 3.12\n<!--\nUse Python 2\n-->\n~~~text\nUse Python 3.8\n~~~")
        self.put(".cursorrules", "Python >=3.11")
        self.assertEqual(self.rules(), [])

    def test_shell_commands_are_never_executed(self):
        self.put("CLAUDE.md", "```sh\n# node old.js\npython marker.py\n./missing.sh\n```")
        marker = self.root / "DID_RUN"
        self.put("marker.py", f"open({str(marker)!r}, 'w').close()")
        self.assertEqual(self.rules(), ["AC201"])
        self.assertFalse(marker.exists())

    def test_no_cross_scope_false_positives(self):
        self.put("AGENTS.md", "Use Node 20")
        self.put(".claude/rules/api/old.md", "---\npaths:\n  - 'v1/**'\n---\nUse Node 18")
        self.put(".cursor/rules/gui.mdc", "---\nglobs: '*.js'\n---\nUse Node 22")
        self.put(".github/instructions/native.instructions.md", '---\napplyTo: "app/**"\n---\nNode 24')
        self.assertEqual(self.rules(), ["AC304"] * 3)

    def test_unconditional_cursor_and_claude(self):
        self.put(".claude/CLAUDE.md", "Use npm.")
        self.put(".cursor/rules/setup.mdc", "---\nalwaysApply: true\n---\nUse pnpm.")
        self.assertEqual(self.rules(), ["AC103"])

    def test_policy_exclusions(self):
        self.put("AGENTS.md", "Use yarn or npm.\nNever use npm.\nUse pnpm instead of npm.")
        self.put(".github/copilot-instructions.md", "pnpm kullanın")
        self.assertEqual(self.rules(), [])
        self.put("AGENTS.md", "pnpm kullanmayın.")
        self.assertEqual(self.rules(), ["AC106"])

    def test_mixed_locks_and_manager(self):
        self.put("AGENTS.md", "Use bun.")
        self.put("yarn.lock", "")
        self.put("package-lock.json", "{}")
        self.assertEqual(self.rules(), ["AC105"])
        self.put("package.json", '{"packageManager":"pnpm@9"}')
        self.assertCountEqual(self.rules(), ["AC104", "AC105"])

    def test_cursor_wrong_extension_and_copilot_misplaced(self):
        self.put(".cursor/rules/ignored.md", "Use Go 1.23")
        self.put("copilot-instructions.md", "Use Go 1.22")
        self.assertCountEqual(self.rules(), ["AC301", "AC305"])

    def test_override_and_bom(self):
        self.put("AGENTS.md", "Use Python 3.8")
        self.put("AGENTS.override.md", "\ufeffUse Python 3.12")
        self.put("CLAUDE.md", "Use Python 3.12")
        self.assertEqual(self.rules(), ["AC302"])

    def test_versions_from_manifests(self):
        self.put("AGENTS.md", "Node.js 20")
        self.put(".nvmrc", "18")
        self.assertEqual(self.rules(), ["AC102"])
        self.assertEqual(self.run_tool()[0], 0)
        self.assertEqual(self.run_tool("--fail-on", "warning")[0], 1)
        self.assertEqual(self.run_tool("--fail-on", "warning", "--ignore", "AC102")[0], 0)

    def test_empty_repo_and_protected_files(self):
        self.assertEqual(self.run_tool()[0], 2)
        self.put("AGENTS.md", "Use Node 22")
        self.assertEqual(self.run_tool("-o", str(self.root / "AGENTS.md"))[0], 2)
        self.assertEqual((self.root / "AGENTS.md").read_text(), "Use Node 22")

    def test_cli_and_formatting(self):
        self.put("AGENTS.md", "\nRead [notes](lost.md)\n")
        self.assertEqual(self.run_tool()[0], 1)
        report = json.loads(self.run_tool("-f", "json")[1])
        self.assertEqual(report, scan(self.root))
        self.assertNotIn(str(self.root), self.run_tool("-f", "html")[1])
        sarif = json.loads(self.run_tool("-f", "sarif")[1])
        result = sarif["runs"][0]["results"][0]
        self.assertEqual(result["locations"][0]["physicalLocation"]["region"]["startLine"], 2)
        dest = self.root / "report.html"
        self.assertEqual(self.run_tool("-o", str(dest), "-f", "html", "--fail-on", "never")[0], 0)
        self.assertIn("AC201", dest.read_text())

    def test_instruction_symlink(self):
        self.put("elsewhere/notes.md", "Use Node 20")
        try:
            (self.root / ".claude").symlink_to(self.root / "elsewhere", target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assertEqual(self.rules(), ["AC001"])
        self.assertFalse(scan(self.root)["files"])

    def test_binary_and_invalid_input(self):
        self.put("AGENTS.md", "a" * 4097)
        (self.root / "CLAUDE.md").write_bytes(b"\xff\xfe\x11")
        self.put(".cursorrules", "\x00")
        self.assertEqual(self.rules(), ["AC001"] * 3)

    def test_symlink_output_is_protected(self):
        target = self.root / "result.txt"
        self.put("CLAUDE.md", "Use Node 20")
        link = self.root / "symlink.txt"
        try:
            link.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assertEqual(self.run_tool("-o", str(link))[0], 2)
        self.assertFalse(target.exists())

    def test_error_never_hides_scan_failure(self):
        self.assertEqual(self.run_tool("--fail-on", "never")[0], 2)

    def test_stable_when_project_is_relocated(self):
        self.put("CLAUDE.md", "Use Node 20")
        self.put("AGENTS.md", "Use Node 18")
        self.put("sub/CLAUDE.md", "Use Node 20")
        self.put("sub/AGENTS.md", "Use Node 18")
        self.assertEqual(scan(self.root), scan(self.root / "sub"))

    def test_no_raw_arguments(self):
        self.put("AGENTS.md", "Run `python absent.py --token SAFE_SENTINEL`.")
        for fmt in ("text", "json", "sarif", "html"):
            status, result, _ = self.run_tool("-f", fmt)
            self.assertEqual(status, 1)
            self.assertNotIn("SAFE_SENTINEL", result)

    def test_specific_copilot_glob_is_not_global(self):
        self.put(".github/instructions/global.instructions.md", "---\napplyTo: '**'\n---\nUse Node 18")
        self.put("AGENTS.md", "Use Node 20")
        self.assertEqual(self.rules(), ["AC101"])
