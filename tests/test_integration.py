"""CLI behavior across report baselines and workflow annotations."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from agent_file_check.cli import main, format_report
from agent_file_check.check import scan


class Integrations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.guide = self.root / "AGENTS.md"
        self.guide.write_text("Use Node 20\n[guide](gone.md)\n", encoding="utf-8")
        self.old = self.root / "report.json"
        self.old.write_text(json.dumps(scan(self.root)), encoding="utf-8")

    def compare(self, fmt="text"):
        buf = StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            code = main([str(self.root), "--baseline", str(self.old), "-f", fmt])
        return code, buf.getvalue()

    def test_changed_line_existing_issue(self):
        self.guide.write_text("# Policy\nUse Node 20\n[guide](gone.md)\n", encoding="utf-8")
        status, text = self.compare()
        self.assertEqual(status, 0)
        self.assertIn("No new findings", text)
        self.assertIn("No new findings", self.compare("html")[1])

    def test_new_issue_visible(self):
        (self.root / "CLAUDE.md").write_text("Use Node 22", encoding="utf-8")
        status, text = self.compare("json")
        self.assertEqual(status, 1)
        report = json.loads(text)
        self.assertEqual(report["baseline"]["matched"], 1)
        self.assertEqual([x["rule"] for x in report["findings"]], ["AC101"])
        status, result = self.compare("github")
        self.assertIn("::error file=CLAUDE.md,line=1,title=AC101::", result)
        self.assertIn("AGENTS.md:1", result)

    def test_invalid_baseline_fails_closed(self):
        self.old.write_text("bad data", encoding="utf-8")
        self.assertEqual(self.compare()[0], 2)

    def test_escaped_properties_and_message(self):
        report = scan(self.root)
        finding = report["findings"][0]
        finding.update(path="a,b:c%d.md", message="line1\r\n::warning::hello%")
        result = format_report(report, "github")
        self.assertIn("file=a%2Cb%3Ac%25d.md", result)
        self.assertIn("line1%0D%0A::warning::hello%25", result)
        self.assertEqual(len(result.splitlines()), 2)
