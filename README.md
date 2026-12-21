# Agent File Check

[Türkçe](README.tr.md) · [Quick start](#try-it-in-one-minute) · [GitHub Actions](#github-actions) · [Rules](#rule-reference) · [Contributing](CONTRIBUTING.md)

**Catch conflicting setup instructions before an AI coding assistant follows them.**

A local, read-only Python CLI for teams using Codex, Claude Code, Cursor and
GitHub Copilot in the same repository. It compares explicit runtime and
package-manager requirements, checks local references and points to both
sides of a mismatch. No model, API key, network access or project build required.

| Agent instructions | Project evidence | Result |
| --- | --- | --- |
| Codex asks for .NET 8, Claude asks for .NET 9 | `global.json` pins 8.0.404 | Flag the disagreement and point to the SDK version |
| Copilot suggests npm | `package.json` selects pnpm | Show both locations |
| Cursor suggests a script that no longer exists | Local file tree | Flag the missing path without running the script |

[Example with drift](examples/conflict) · [Corrected example](examples/clean)

## A two-line example

If `AGENTS.md` requires .NET 8 while `CLAUDE.md` requires .NET 9, the report
identifies where to make a decision. The same run compares each instruction
with the SDK declared in `global.json`.

```text
ERROR AC101  CLAUDE.md:3  Conflicting .NET requirements: 9 vs 8.
  See AGENTS.md:3
  Align these instructions or put target-specific rules in separate scopes.

WARNING AC102  CLAUDE.md:3  Requested .NET 9 differs from project setting 8.0.404.
  See global.json:3
  Confirm the intended development environment and update the stale value.
```

## Try it in one minute

With Python 3.11 or newer, clone the repository and try the included fixtures.

```sh
git clone https://github.com/Zeyneppsahin6/agent-file-check.git
cd agent-file-check
```

On Windows, use `python` in place of `python3`.

```sh
python3 -m agent_file_check examples/conflict --fail-on never
python3 -m agent_file_check examples/clean
python3 -m agent_file_check examples/conflict -f html -o demo.report.html --fail-on never
```

The first example intentionally produces **5 errors and 2 warnings**. The second
produces zero findings. Open the HTML file in your browser to filter by severity,
rule, filename or search term. The report also works without JavaScript.

### Scan your own repository

For an isolated run, build a portable Python archive and pass the checkout to scan
as an argument. Run the checker from a trusted location outside the target.

```sh
python3 scripts/build_zipapp.py
python3 -I dist/agent-file-check.pyz /path/to/project
```

Alternatively, install this checkout with `python3 -m pip install .` in a virtual
environment. The build uses setuptools. The installed program has no third-party
runtime dependencies.

```sh
agent-file-check /path/to/project --fail-on warning
agent-file-check /path/to/project -f json -o result.json
agent-file-check /path/to/project -f sarif -o result.sarif --fail-on never
agent-file-check /path/to/project --ignore AC304 --ignore AC302
```

## Review only new findings

Start with an unfiltered JSON report from a trusted revision of your project.
Keep this file unchanged while you review a proposed change.

```sh
agent-file-check . --format json -o known.json --fail-on never
# After editing the instructions
agent-file-check . --baseline known.json --fail-on warning
```

The comparison uses the rule, severity, path, message and related paths.
Moving a line or changing the hint alone leaves it matched. Duplicate findings
are matched one at a time. The baseline must be a regular UTF-8 JSON file
without symlinked path components, up to 8 MiB and 2000 findings.
A finding that disappears is reported as unmatched. Review it before refreshing
the baseline, especially if an instruction file was removed.

## GitHub Actions

This composite action works with Python 3.11+ on the runner. It prints annotations
next to affected lines. The action itself only reads local files. GitHub stores
the resulting annotations in the workflow logs.

```yaml
name: Agent instructions
on: [pull_request]
permissions:
  contents: read
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - uses: Zeyneppsahin6/agent-file-check@v0.2.0
        with:
          root: .
          fail-on: warning
```

The optional `baseline` input is a path to a saved JSON report.
Pin third-party actions to a reviewed commit in sensitive workflows.

## Pre-commit

For teams using pre-commit, add this entry to `.pre-commit-config.yaml`.

```yaml
repos:
  - repo: https://github.com/Zeyneppsahin6/agent-file-check
    rev: v0.2.0
    hooks:
      - id: agent-file-check
```

## What gets checked

| Source | Scope |
| --- | --- |
| `AGENTS.md`, `AGENTS.override.md` | Repository root. A nonempty override separates the base file from global comparisons. |
| `CLAUDE.md`, `.claude/CLAUDE.md`, `.claude/rules/**/*.md` | Global unless rule front matter includes `paths`. |
| `.github/copilot-instructions.md`, `.github/instructions/**/*.instructions.md` | Path-specific rules stay separate unless `applyTo` is `**` or `**/*`. |
| `.cursorrules`, `.cursor/rules/**/*.mdc` | Root legacy rules and rules declaring `alwaysApply: true` participate in global comparisons. |
| `global.json`, `.nvmrc`, `.node-version`, `.python-version`, `pyproject.toml`, `package.json` | Root SDK pins, Node engines, Python requirements and JS package-manager declarations. |
| npm, pnpm, Yarn and Bun lockfiles | Root-level presence only. Multiple managers are reported for review. |

### Rule reference

| ID | Level | Signal |
| --- | --- | --- |
| AC001 | Error | Unreadable, oversized, linked or invalid instruction input |
| AC101 | Error | Disjoint runtime constraints in the same scope |
| AC102 | Warning | Runtime instruction differs from a project setting |
| AC103 | Error | Package-manager requirements disagree |
| AC104 | Warning | Package-manager instruction differs from project metadata |
| AC105 | Warning | Root lockfiles or the declared package manager disagree |
| AC106 | Error | The same package manager is required and explicitly forbidden |
| AC201 | Error | Missing Markdown link, file import or script path |
| AC202 | Error | Missing script in the root package.json |
| AC203 | Warning | Path outside the checkout, symbolic link or unverifiable target |
| AC204 | Warning | A script command lacks a readable, valid root package.json |
| AC205 | Error | A simple `make target` points to an unknown literal target |
| AC206 | Warning | A Make invocation lacks a readable root makefile |
| AC301 | Warning | Plain .md rule inside .cursor/rules |
| AC302 | Info | Root AGENTS.override.md takes priority in Codex |
| AC303 | Info | Empty instruction file |
| AC304 | Info | Conditional rule isolated from other files |
| AC305 | Warning | Root copilot-instructions.md outside .github |

### Examples of recognized language

Examples include `Use .NET 8`, `Node.js >=20 <23`, `Python 3.11+`,
`JDK 21`, `Go 1.23`, `Rust 1.80`, `Use pnpm`, `Never use npm`,
`.NET 8 kullanın` and `En az Python 3.11 kullan`. Partial versions are
prefixes, so 8.0.404 satisfies 8. Only clearly disjoint numeric ranges conflict.

Local Markdown links and bare `@docs/build.md` imports resolve from their
instruction file. Explicit script commands like `python scripts/check.py`,
`./build.sh` and `npm run lint` resolve at the repository root. Commands can
appear at the start of a line, inside inline code or in labeled shell blocks.
Simple `make test` commands are checked against the first available root file
in the order GNUmakefile, makefile, Makefile. Dynamic targets, include directives,
flags and compound Make commands are skipped. The checker never executes commands.

## CI and output

| Option | Meaning |
| --- | --- |
| `--format` or `-f` | text (default), json, html, sarif or github |
| `--output` or `-o` | Create a new UTF-8 file. Existing files are protected. Default is stdout. |
| `--fail-on` | error (default), warning, info or never |
| `--baseline` | Omit known findings from an earlier JSON report before filtering. |
| `--ignore` | Skip a specific rule in the report and exit policy. Repeat to skip multiple rules. |

Exit status **0** means below the selected threshold, **1** means a finding met
it, and **2** indicates a scan, argument or output problem, including a missing
instruction set. `--fail-on never` still returns 2 on operational errors.
Machine-readable reports include relative paths and 1-based line numbers.

In a CI job with a trusted copy of the checker already installed, add a step
such as the following. Pick the threshold that suits your repository.

```yaml
- name: Check coding-agent instructions
  run: agent-file-check . --fail-on warning
```

## Boundaries

- This is a static heuristic check. Review the evidence before editing a file.
  It does not simulate any vendor's full precedence or prompt-loading behavior.
- Choose one project root at a time. Nested application roots, arbitrary linked
  documents, personal settings and user-level files are outside discovery.
- Conditional rules are checked individually. The checker does not evaluate
  overlapping globs or parse general YAML. Per-file comparisons to root settings
  are advisory, including scoped rules.
- Complex version syntax, alternative versions, historical wording and prose
  can be skipped or misclassified. Optional malformed version pins are skipped.
  Shell pipelines, executable availability and workspace-specific npm scripts
  are outside the command checks.
- Regular UTF-8 instructions up to 512 KiB each, 4096 characters per line,
  128 instruction entries, 4 MiB total and 2000 findings. Avoid scanning a
  changing checkout. External paths and symlinks are never used as imports.
- The scanner does not send telemetry. Reports include filenames, local target
  names, script names and version numbers. Review them before sharing.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and rule design. The source
includes a [CI workflow](.github/workflows/test.yml) and a repeatable portable
build. Version 0.2.0 is an early release. No endorsement by any AI vendor is implied.

**License** — [MIT](LICENSE).
