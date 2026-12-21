# Changelog

## 0.2.0

- Compare a scan with a previous JSON report using `--baseline`. Line number changes do not create new findings.
- Report missing literal Make targets without running Make.
- Export GitHub workflow annotations and run the checker as a composite action or a pre-commit hook.
- Skip more negated command examples. Keep the offline HTML report usable with empty and filtered results.

## 0.1.0 · local preview

- Introduced runtime and package-manager consistency checks, reference checks,
  instruction scope handling and local HTML, text, JSON and SARIF output.
