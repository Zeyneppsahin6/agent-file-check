"""Command-line renderer, CI output and exit-code policy."""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote

from . import __version__, html_report
from .check import LEVELS, scan
from .baseline import apply_baseline


def _text(report: dict) -> str:
    files, stats = report["files"], report["summary"]
    lines = [f"Agent File Check  {report['version']}  |  {len(files)} instruction file(s)"]
    if "baseline" in report:
        stats_old = report["baseline"]
        lines.append(f"Baseline: {stats_old['matched']} known, {stats_old['unmatched']} no longer matched.")
    for finding in report["findings"]:
        lines.append(f"\n{finding['level'].upper()} {finding['rule']}  "
                     f"{finding['path']}:{finding['line']}  {finding['message']}")
        for other in finding["related"]:
            lines.append(f"  See {other['path']}:{other['line']}")
        lines.append("  " + finding["hint"])
    if not report["findings"]:
        lines.append("No new findings." if "baseline" in report else "No findings.")
    lines.append(f"\n{stats['error']} errors, {stats['warning']} warnings, {stats['info']} notes")
    return "\n".join(lines) + "\n"


def _sarif(report: dict) -> dict:
    def place(src):
        return {"physicalLocation": {"artifactLocation": {"uri": quote(src["path"])},
                                     "region": {"startLine": src["line"]}}}
    results = []
    for row in report["findings"]:
        item = {"ruleId": row["rule"], "level": "note" if row["level"] == "info" else row["level"],
                "message": {"text": row["message"] + " " + row["hint"]},
                "locations": [place(row)]}
        if row["related"]:
            item["relatedLocations"] = [
                {**place(src), "id": i, "message": {"text": "Related instruction or setting"}}
                for i, src in enumerate(row["related"], 1)]
        results.append(item)
    driver = {"name": "Agent File Check", "semanticVersion": report["version"],
              "rules": [{"id": key} for key in sorted({r["ruleId"] for r in results})]}
    return {"version": "2.1.0", "runs": [{"tool": {"driver": driver}, "results": results}]}


def _github(report: dict) -> str:
    """Escape both properties and message data in workflow annotations."""
    def escaped(text, prop=False):
        text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return text.replace(":", "%3A").replace(",", "%2C") if prop else text

    output = []
    for finding in report["findings"]:
        severity = "notice" if finding["level"] == "info" else finding["level"]
        message = finding["message"] + " " + finding["hint"]
        for other in finding["related"]:
            message += f" See {other['path']}:{other['line']}."
        output.append(f"::{severity} file={escaped(finding['path'], True)},line={finding['line']},"
                      f"title={finding['rule']}::{escaped(message)}")
    stats = report["summary"]
    output.append(f"Agent File Check: {stats['error']} errors, {stats['warning']} warnings, {stats['info']} notes")
    return "\n".join(output) + "\n"


def format_report(report: dict, fmt: str) -> str:
    if fmt == "github":
        return _github(report)
    if fmt == "text":
        return _text(report)
    if fmt == "html":
        return html_report.render(report)
    data = _sarif(report) if fmt == "sarif" else report
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent-file-check",
        description="Find conflicts and stale references in coding-agent instructions offline.",
        epilog="Exit codes: 0 below threshold, 1 findings at threshold, 2 scan or output failure.")
    parser.add_argument("root", type=Path, nargs="?", default=Path("."), help="repository root (default: .)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-f", "--format", choices=["text", "json", "html", "sarif", "github"], default="text")
    parser.add_argument("-o", "--output", type=Path, help="save a new report. Existing files are protected")
    parser.add_argument("--fail-on", choices=[*LEVELS, "never"], default="error",
                        help="minimum severity that exits with status 1 (default: error)")
    parser.add_argument("--baseline", type=Path, metavar="REPORT.json",
                        help="compare with a previous JSON report and list only new findings")
    parser.add_argument("--ignore", action="append", metavar="RULE", default=[],
                        help="omit one rule, e.g. --ignore AC304 (repeatable)")
    args = parser.parse_args(argv)
    valid = {"AC001", "AC101", "AC102", "AC103", "AC104", "AC105", "AC106", "AC201", "AC202", "AC203", "AC204",
             "AC205", "AC206", "AC301", "AC302", "AC303", "AC304", "AC305"}
    if set(args.ignore) - valid:
        parser.error("unknown rule in --ignore")
    try:
        report = scan(args.root)
        if args.baseline:
            report = apply_baseline(report, args.baseline)
        if args.ignore:
            report["findings"] = [r for r in report["findings"] if r["rule"] not in args.ignore]
            report["summary"] = {k: sum(r["level"] == k for r in report["findings"]) for k in LEVELS}
        content = format_report(report, args.format)
        if args.output:
            # A dangling Windows symlink can redirect an exclusive create.
            # Check the directory entry itself, then still use exclusive mode.
            try:
                args.output.lstat()
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        else:
            sys.stdout.write(content)
    except FileExistsError:
        print("agent-file-check: output already exists. Choose a new report name.", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
    except (ValueError, OSError, RuntimeError) as exc:
        message = str(exc) if type(exc) is ValueError else "Cannot access the input or output path."
        print(f"agent-file-check: {message}", file=sys.stderr)
        return 2
    if args.fail_on == "never":
        return 0
    return int(any(report["summary"][level] for level in LEVELS[:LEVELS.index(args.fail_on) + 1]))
