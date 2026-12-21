import base64
import hashlib
import re
import unittest

from agent_file_check.html_report import render


def example():
    return {
        "version": "0.1.0",
        "files": ["AGENTS.md", "CLAUDE.md"],
        "manifests": ["global.json"],
        "summary": {"error": 1, "warning": 0, "info": 0},
        "findings": [{
            "rule": "AC101",
            "level": "error",
            "message": "Conflicting SDK versions",
            "path": "AGENTS.md",
            "line": 2,
            "related": [{"path": "CLAUDE.md", "line": 7}],
            "hint": "Match the SDK in global.json.",
        }],
    }


class HtmlReportTests(unittest.TestCase):
    def test_clean_is_distinct_from_empty(self):
        report = example()
        report.update(findings=[], summary={})
        self.assertIn("No findings", render(report))
        report["files"] = []
        output = render(report)
        self.assertIn("No instruction files found", output)
        self.assertNotIn("No findings", output)

    def test_all_locations_and_filters(self):
        report = example()
        page = render(report)
        for text in ("Agent File Check", "2 instruction files and 1 manifest",
                     "AGENTS.md:2", "CLAUDE.md:7", "global.json", "AC101",
                     'type="search"', 'data-filter="error"', report["findings"][0]["hint"]):
            self.assertIn(text, page)
        self.assertEqual(page, render(report))

    def test_no_active_html_or_hidden_metadata_injected(self):
        payload = '</script><img src=x onerror="oops()">&'
        report = example()
        report.update(files=[payload], manifests=[payload], version=payload, private="DO_NOT_INCLUDE")
        row = report["findings"][0]
        for key in ("level", "rule", "message", "hint", "line", "path"):
            row[key] = payload
        row["related"] = [{"path": payload, "line": payload}]
        output = render(report)
        self.assertNotIn("<img", output)
        self.assertEqual(output.count("</script>"), 1)
        self.assertIn("&lt;/script&gt;", output)
        self.assertNotIn("DO_NOT_INCLUDE", output)

    def test_content_policy_only_permits_bundled_script_and_style(self):
        output = render(example())
        self.assertIn("default-src 'none'", output)
        for tag in ("script", "style"):
            content = re.search(fr"<{tag}>(.*?)</{tag}>", output, re.S).group(1)
            digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", output)

    def test_absolute_file_locations_do_not_escape(self):
        report = example()
        report["files"] = ["/Users/private/project/AGENTS.md"]
        report["findings"][0]["path"] = r"C:\private\repo\CLAUDE.md"
        report["findings"][0]["related"][0]["path"] = "../private/project/notes.md"
        self.assertNotIn("private", render(report))
