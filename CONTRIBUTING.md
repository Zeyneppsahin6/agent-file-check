# Contributing

Bug reports with a two-file example are especially useful. Replace private names,
paths and credentials with placeholders before sharing anything.

## Work locally

Use Python 3.11 or later. No account or API key is required.

```sh
python3 -Werror -m unittest discover -s tests -v
python3 scripts/build_zipapp.py
python3 -I dist/agent-file-check.pyz . --fail-on warning
```

Run `node tests/filters.cjs` when changing HTML filters. Node is only needed for
that test. The CLI has no Node dependency.

## Propose a rule

1. Show a small public example with the expected file and line number.
2. Include a similar case that should remain silent, especially a scoped rule or a negation.
3. Decide whether a mismatch is definite enough to fail a build. Prefer a warning when the context may vary.
4. Use a stable identifier and actionable wording. Keep command arguments, complete source lines and absolute paths out of reports.
5. Cover the change with unit tests and update the rule table in the README.

Keep changes focused. A report must work offline even when the scanned repository
is untrusted. Never call a package manager, import a target module or run a script
from an instruction file. Contributions are accepted under the repository's MIT license.
