"""Stable matching and malformed-baseline handling."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

from agent_file_check.baseline import apply_baseline
from agent_file_check.check import scan


def issue(**updates):
    return {
        "rule": "AC101", "level": "error", "path": "CLAUDE.md", "line": 7,
        "message": "Conflicting Node.js requirements: 20 vs 18.", "hint": "Check versions.",
        "related": [{"path": "AGENTS.md", "line": 5}],
        **updates,
    }


class BaselineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "baseline.json"

    def save(self, *items):
        self.path.write_text(json.dumps({"findings": items}), encoding="utf-8-sig")

    def test_real_scan_after_editing(self):
        doc = self.root / "AGENTS.md"
        doc.write_text("Use Python 3.12", encoding="utf-8")
        (self.root / "CLAUDE.md").write_text("Use Python 3.11", encoding="utf-8")
        self.path.write_text(json.dumps(scan(self.root)), encoding="utf-8")
        doc.write_text("# New heading\nUse Python 3.12\n[guide](gone.md)", encoding="utf-8")
        current = scan(self.root)
        snapshot = deepcopy(current)
        result = apply_baseline(current, self.path)
        self.assertEqual(current, snapshot)
        self.assertEqual(result["files"], current["files"])
        self.assertEqual(result["summary"], {"error": 1, "warning": 0, "info": 0})
        self.assertEqual(result["baseline"], {"matched": 1, "unmatched": 0})
        self.assertEqual([item["rule"] for item in result["findings"]], ["AC201"])

    def test_ignore_line_hint_and_related_order(self):
        self.save(issue(related=[{"path": "a", "line": 2}, {"path": "b", "line": 1}]))
        current = issue(line=42, hint="Revised", related=[{"path": "b", "line": 7}, {"path": "a", "line": 5}])
        result = apply_baseline({"findings": [current]}, self.path)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["summary"], {"error": 0, "warning": 0, "info": 0})

    def test_no_suppression_if_any_identity_field_changes(self):
        self.save(issue())
        changed = [issue(rule="AC102"), issue(level="warning"), issue(path=".cursorrules"),
                   issue(message="Different versions."), issue(related=[{"path": "other", "line": 6}])]
        result = apply_baseline({"findings": changed}, self.path)
        self.assertEqual(result["findings"], changed)
        self.assertEqual(result["baseline"], {"matched": 0, "unmatched": 1})
        self.assertEqual(result["summary"], {"error": 4, "warning": 1, "info": 0})

    def test_duplicates_match_only_once(self):
        self.save(issue(), issue(), issue(rule="AC201"))
        current = [issue(line=n) for n in (4, 8, 15)]
        result = apply_baseline({"findings": current}, self.path)
        self.assertEqual(result["findings"], [current[-1]])
        self.assertEqual(result["baseline"], {"matched": 2, "unmatched": 1})

    def test_empty_scan_with_old_issues(self):
        self.save(issue(), issue())
        result = apply_baseline({"findings": []}, self.path)
        self.assertEqual(result["baseline"], {"matched": 0, "unmatched": 2})

    def test_invalid_json_and_schema(self):
        for raw in (b"bad json", b"\xff", b"null", b"{}", b"[]", b'{"findings":{}}',
                    b'{"findings":[null]}', b"[" * 3000 + b"]" * 3000):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                apply_baseline({"findings": []}, self.path)
        for row in (issue(level="critical"), issue(message=[]), issue(path=None),
                    issue(related=[{}]), issue(related="wrong"), issue(related=None)):
            self.save(row)
            with self.assertRaises(ValueError):
                apply_baseline({"findings": []}, self.path)

    def test_size_limits(self):
        self.save(*([issue()] * 2001))
        with self.assertRaisesRegex(ValueError, "2000"):
            apply_baseline({"findings": []}, self.path)
        with self.path.open("wb") as stream:
            stream.truncate(8 * 1024 * 1024 + 1)
        with self.assertRaisesRegex(ValueError, "8 MiB"):
            apply_baseline({"findings": []}, self.path)

    def test_missing_and_directory(self):
        for path in (self.path, self.root):
            with self.assertRaisesRegex(ValueError, "[Bb]aseline"):
                apply_baseline({"findings": []}, path)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires FIFO support")
    def test_special_file(self):
        os.mkfifo(self.path)
        with self.assertRaisesRegex(ValueError, "regular file"):
            apply_baseline({"findings": []}, self.path)

    def test_symlink_in_file_or_parent(self):
        self.save()
        direct = self.root / "link"
        parent = self.root / "alias"
        try:
            direct.symlink_to(self.path)
            parent.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        for path in (direct, parent / self.path.name):
            with self.assertRaisesRegex(ValueError, "symbolic links"):
                apply_baseline({"findings": []}, path)
