"""Build a portable CLI using only the Python standard library."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def build() -> Path:
    out = ROOT / "dist" / "agent-file-check.pyz"
    out.parent.mkdir(exist_ok=True)
    content = {"__main__.py": b"from agent_file_check.cli import main\nraise SystemExit(main())\n",
               "LICENSE": (ROOT / "LICENSE").read_bytes()}
    for file in sorted((ROOT / "agent_file_check").glob("*.py")):
        content[file.relative_to(ROOT).as_posix()] = file.read_bytes()
    with ZipFile(out, "w") as archive:
        for name, data in content.items():
            entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    return out


if __name__ == "__main__":
    print(build().name)
