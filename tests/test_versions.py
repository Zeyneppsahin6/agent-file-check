"""Version constraints, direct policies and manifest safety."""

import os
import tempfile
import unittest
from pathlib import Path

from agent_file_check.versions import extract_versions, incompatible, project_versions


class InstructionVersions(unittest.TestCase):
    def test_multiple_runtimes(self):
        self.assertEqual(
            extract_versions("Use .NET SDK 8.0.404, Python 3.12.x and Node.js v20."),
            [("dotnet", "8.0.404"), ("python", "3.12.x"), ("node", "20")],
        )

    def test_aliases(self):
        self.assertEqual(
            extract_versions("JDK 21, Golang 1.23, Rust 1.77, dotnet 8, nodejs: 22"),
            [("java", "21"), ("go", "1.23"), ("rust", "1.77"), ("dotnet", "8"), ("node", "22")],
        )

    def test_english_and_turkish_bounds(self):
        for text in ("Python 3.11+", "Python >= 3.11", "At least Python 3.11",
                     "Python 3.11 or newer", "En az Python 3.11 kullan",
                     "Python 3.11 ve üzeri", "Python sürümü: ≥3.11"):
            with self.subTest(text=text):
                self.assertEqual(extract_versions(text), [("python", ">=3.11")])

    def test_range_and_markdown(self):
        self.assertEqual(extract_versions("Require **Python** `>= 3.11, < 3.14`"),
                         [("python", ">=3.11,<3.14")])
        self.assertEqual(extract_versions("Node >=18 <20"), [("node", ">=18,<20")])
        self.assertEqual(extract_versions("Python3.11"), [("python", "3.11")])

    def test_skip_non_policies(self):
        for text in ("Do not use Python 2.", "Node.js 18 is deprecated.",
                     "Eski .NET 7 sürümü", ".NET 7 kullanmayın", "Örnek: Java 11",
                     "Rust 2021 edition", "Run /node/32", "go 2 steps", "JavaScript 4.5",
                     "Node 18 or 20", "Python 3.11 veya Python 3.12", "Node 16–20",
                     "Node 18.x || >=20", "Node 18 (deprecated)", "For example, Node.js 10",
                     "Support Node 22 and Node 24", "Use .NET 7 or .NET 8",
                     "Python 3.11-rc1", "Node 20.1.2-beta.2"):
            with self.subTest(text=text):
                self.assertEqual(extract_versions(text), [])

    def test_negative_clause(self):
        self.assertEqual(extract_versions("Don't use .NET 7; use .NET 8."), [("dotnet", "8")])
        self.assertEqual(extract_versions("Use Node 20, not Node 18."), [("node", "20")])
        self.assertEqual(extract_versions("Migrate from Node 18 to Node 20."), [("node", "20")])

    def test_overlap(self):
        for a, b in (("8", "8.0.413"), ("20.x", "20.2"), ("v18", ">=18"),
                     (">=3.11, <3.14", "3.13.x"), ("3.11+", "3.12"),
                     ("~=3.10", "3.11"), ("^18", "18.99"), ("<=20", "20")):
            with self.subTest(a=a, b=b):
                self.assertFalse(incompatible(a, b))
                self.assertFalse(incompatible(b, a))

    def test_disjoint(self):
        for a, b in (("8", "9.0.1"), ("3.10", "3.11"), ("3.9.99", ">= 3.10"),
                     (">=3.11,<3.13", "3.13.x"), ("<20", "20"), ("^18.2", "19"),
                     ("~20.5", "20.6"), ("^0.2.1", "0.3"), ("~=3.11.1", "3.12"),
                     (">3.11.2", "3.11.2"), ("1.0.2", "1.0.20")):
            with self.subTest(a=a, b=b):
                self.assertTrue(incompatible(a, b))
                self.assertTrue(incompatible(b, a))

    def test_unknown_constraints(self):
        for value in ("", "*", "latest", "lts/*", "2 || 3", "18 - 20", "3.11.1-alpha", ">=2,<1"):
            with self.subTest(value=value):
                self.assertFalse(incompatible(value, "99"))


class ProjectVersions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_pins_and_positions(self):
        files = {
            ".nvmrc": "# default\nv20 # LTS\n", ".node-version": "20.1",
            ".python-version": "\n3.12.1",
            "global.json": '{\n"sdk": {\n "version": "8.0.100"\n}}',
            "package.json": '{"engines": {\n "node": ">= 20 < 23"}}',
            "pyproject.toml": "[project]\nname = 'demo'\nrequires-python = '>=3.11, <4'",
        }
        for name, body in files.items():
            (self.root / name).write_text(body, encoding="utf-8")
        self.assertCountEqual(project_versions(self.root), [
            ("node", "20", 2, ".nvmrc"), ("node", "20.1", 1, ".node-version"),
            ("python", "3.12.1", 2, ".python-version"), ("dotnet", "8.0.100", 3, "global.json"),
            ("node", ">=20,<23", 2, "package.json"), ("python", ">=3.11,<4", 3, "pyproject.toml"),
        ])

    def test_skip_invalid_or_unknown_manifests(self):
        for name, body in (("global.json", '{"sdk":false}'), ("package.json", "bad json"),
                           ("pyproject.toml", "[project"), (".python-version", "3.10\n3.11"),
                           (".nvmrc", "lts/*")):
            (self.root / name).write_text(body, encoding="utf-8")
        (self.root / ".node-version").write_bytes(b"\xff")
        self.assertEqual(project_versions(self.root), [])

    def test_ignore_unsafe_sources(self):
        (self.root / ".python-version").write_bytes(b"3.12" + b" " * 524288)
        (self.root / "global.json").mkdir()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / ".nvmrc")
        self.assertEqual(project_versions(self.root), [])

    def test_skip_symlinks(self):
        target = self.root / "external"
        target.write_text("20", encoding="utf-8")
        try:
            (self.root / ".nvmrc").symlink_to(target)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.assertEqual(project_versions(self.root), [])
