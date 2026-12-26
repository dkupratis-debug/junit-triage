# junit-triage

[![CI](https://github.com/dkupratis-debug/junit-triage/actions/workflows/ci.yml/badge.svg)](https://github.com/dkupratis-debug/junit-triage/actions/workflows/ci.yml)
[![CodeQL](https://github.com/dkupratis-debug/junit-triage/actions/workflows/codeql.yml/badge.svg)](https://github.com/dkupratis-debug/junit-triage/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Portfolio](https://dkupratis-debug.github.io/)

**Which failing tests should you inspect together?** Turn JUnit XML into a small, reproducible triage report without copying raw test logs into it.

This Python CLI counts actual test cases, groups failures and errors by their reported exception types, and writes Markdown or JSON. It is a single-run triage tool. A shared exception type is a useful starting point for investigation, **not proof of a shared root cause**.

## Demo

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo-poster.png">
  <img src="docs/demo.gif" alt="Terminal demo of junit-triage on the fictional fixtures/synthetic.xml report. The Markdown summary counts 1 report, 3 suites and 7 tests: 3 passed, 2 failures, 1 error, 1 skipped and 0 unknown. Failures and errors are grouped by exception type: Error TimeoutError lists Auth.test_login_timeout, and Failure AssertionError lists Tickets.test_reject_blank_title and Tickets.test_reject_invalid_priority. The same file is then summarized as JSON with those two groups, schema_version 1, and matching summary counts.">
</picture>

The clip runs `junit-triage fixtures/synthetic.xml`, holds on the Markdown report grouped by `TimeoutError` and `AssertionError`, then runs `junit-triage fixtures/synthetic.xml --format json` and holds on the JSON summary counts. The fixture is the fictional sample already in this repository.

## Try a fictional report

Requires Python 3.12 or newer. From this repository's folder, in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\junit-triage fixtures/synthetic.xml
.\.venv\Scripts\junit-triage fixtures/synthetic.xml --format json
```

On Linux/macOS, use `python3 -m venv .venv`, then `.venv/bin/python` and `.venv/bin/junit-triage` for the same commands.

The synthetic fixture has **7 cases**: 3 passed, 2 failures, 1 error and 1 skipped. The two assertion failures form one group; the timeout error forms another. All names and diagnostics in `fixtures/` are fictional.

```text
Reports: 1 · Suites: 3 · Tests: 7

Passed  Failures  Errors  Skipped  Unknown
     3         2       1        1        0

Error: TimeoutError — Auth.test_login_timeout
Failure: AssertionError — Tickets.test_reject_blank_title
                         Tickets.test_reject_invalid_priority
```

This abbreviated example illustrates the counts; the CLI produces complete Markdown tables or JSON. Generated examples are in [`examples/synthetic.md`](examples/synthetic.md) and [`examples/synthetic.json`](examples/synthetic.json).

## Use your own files

After activating your virtual environment, or using the full executable path above:

```text
junit-triage unit.xml integration.xml
junit-triage unit.xml --format json --output triage.json
junit-triage unit.xml --fail-on-findings
junit-triage unit.xml --fail-on-findings --fail-on-warnings
```

- Input files are explicit. The tool does not scan folders, fetch URLs, upload data or contact an API. Parse-time external references are refused.
- Output goes to stdout unless `--output` is set. The destination must be a **new file**; an existing file is never overwritten, even when another writer creates it during generation.
- File output is staged in the destination directory and published only after the complete output closes successfully. This requires filesystem hard-link support (for example, NTFS or ext4); unsupported filesystems return exit 2 without a copy/replace fallback. It is not a power-loss durability guarantee. A failed temporary-file cleanup can leave a `.junit-triage-*.tmp` file; if publication already succeeded, the CLI warns and preserves the complete report and its normal exit status.
- Exit **0** means the report was generated, even if tests failed. With `--fail-on-findings`, failures, errors or unknown outcomes produce exit **1** after generating the report. Invalid input or an output error produces exit **2**, including a downstream command closing its output pipe before the report is written.
- `--fail-on-warnings` additionally lets CI reject warning-only reports, including empty reports and inconsistent declared counts, with exit **1** after writing the report. Combine it with `--fail-on-findings` to check both conditions; malformed input/output errors still take precedence with exit **2**.
- All inputs must parse before any report is written. A malformed second file does not leave a misleading summary of only the first file.
- Files referring to the same resolved path are counted once. Repeated testcase elements remain separate observations; this tool does not silently deduplicate retries by name.

To generate JUnit XML from another pytest project, run `python -m pytest --junitxml=unit.xml` **in that project's test environment**, then summarize the resulting file here. No changes to the other project's tests are required.

## What is counted

The root must be `testsuite` or `testsuites`. Namespaced XML and nested suites are supported. Parent suite counters are not added to child counters: every actual testcase element counts once. The suite total counts actual `testsuite` elements, including parent suites.

Testcase children determine the outcome:

| Marker | Outcome |
| --- | --- |
| No outcome marker | Passed |
| `failure` | Failure, usually an assertion mismatch |
| `error` | Error, usually a test setup/execution problem |
| `skipped` | Skipped |
| Retry/flaky extensions without a standard final outcome | Unknown, with a warning |
| A `status` attribute other than `run`, without a standard final outcome | Unknown, with a warning |

Conflicting standard markers generate a warning and use **error → failure → skipped** precedence, so a failure is not counted as a pass. Multiple markers of the same kind still count as one testcase; their sorted unique type names form the group signature. Missing type attributes use `(unspecified)`.

Reported suite `tests`, `failures`, `errors` and `skipped` attributes are checked against the actual descendants. Invalid or inconsistent values produce warnings; they never replace observed totals. Empty reports get an explicit warning. No failure groups alone does **not** prove the test run was complete or healthy.

Direct suite-level `error`, `failure` or `skipped` elements are rejected as unsupported input, rather than ignored or turned into invented testcases. Testcase-level standard outcome children retain precedence over a producer-specific `status` attribute. For example, `status="notrun"` alone is unknown, but an explicit `skipped` child is skipped. Raw status values and diagnostic bodies are not exported.

Output order is stable across input ordering and testcase ordering. There are no timestamps or machine-specific absolute paths in reports. JSON includes `schema_version: 1`, summary counts, source basenames, grouped case references and warnings. Suite paths are arrays in JSON to avoid ambiguity when a suite name itself contains `/`.

## Disclosure and XML safety

Default output includes **source basenames, suite names, class names, case names and exception types**. It deliberately omits failure messages/bodies, stdout, stderr, skipped reasons, properties, attachments and arbitrary XML attributes. There is no “include raw logs” switch.

This is data minimization, **not automatic secret redaction**. A test name or exception type can itself contain a customer identifier or a secret. Review those labels before sharing any generated report. Different input directories can contain the same basename; use distinctive filenames when their origins matter.

Parsing uses the established [`defusedxml`](https://pypi.org/project/defusedxml/) library with DTDs, entity declarations and external references forbidden. Each file is limited to 10 MiB, 100,000 XML elements and 64 levels of nesting; exported metadata labels are limited to 1,024 characters. Oversized or unsupported structures fail with a short diagnostic, without echoing the input body. Control/format characters in labels are made visible, and Markdown cells escape HTML and table delimiters.

A **1 MiB normalized-metadata budget per invocation** counts identifiers, repeated suite paths, warnings and a fixed formatting allowance before grouping/rendering. It includes retained case identifiers even for passing tests. This prevents small, deeply nested reports from expanding into enormous summaries; split large runs into smaller input sets if the limit is reached. This budget measures normalized metadata, not the exact final Markdown/JSON byte length.

Only explicit files are read. These bounds reduce accidental resource use; this CLI is not a general-purpose sandbox for unlimited hostile documents.

## How it complements the other projects

- [`api-test-suite`](https://github.com/dkupratis-debug/api-test-suite) exercises APIs. Its pytest output can be exported as JUnit and summarized here.
- [`log-watcher`](https://github.com/dkupratis-debug/log-watcher) analyzes application logs; this tool analyzes test outcomes instead of arbitrary log text.
- [`ci-regression-report`](https://github.com/dkupratis-debug/ci-regression-report) compares JSON test reports across runs for newly failing, skipped or missing tests. **junit-triage summarizes JUnit XML from one logical run**; it does not compare baselines or claim a failure is a new regression.

The project demonstrates Python packaging, defensive input handling, deterministic reporting and regression tests. It does not claim a measured reduction in triage time, production use, or classification accuracy.

[Follow Dave on GitHub](https://github.com/dkupratis-debug) for practical QA and support-engineering projects.

## Develop and verify

From this repository's folder, in PowerShell:

```powershell
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format --check .
.\.venv\Scripts\python -m build
.\.venv\Scripts\python scripts/check_wheel.py
```

CI runs tests, lint, formatting and package builds on Linux with Python 3.12 and 3.13. A Windows/Python 3.13 job exercises tests, package builds and output-file behavior. Each job installs the built wheel into a temporary location and verifies its module entry point, fixture counts and refusal to overwrite an existing output outside the source checkout. A separate CodeQL workflow analyzes Python and GitHub Actions source without building the project. Both workflows run only on pushes and pull requests, use full commit pins, and disable checkout credential persistence. CI has read-only repository permissions; only the CodeQL analysis job also has `security-events: write` to upload its findings. There is no scheduled workflow or package-publishing step.

Tests cover totals and grouping, nested/namespaced XML, misleading counters, duplicate inputs and case names, contradictory outcomes, retry extensions, malformed XML, XML security restrictions, resource bounds, safe output, CLI exit codes and output-file protection.

## Design and limitations

`report.py` parses and normalizes outcomes; `render.py` renders the structured report; `cli.py` handles arguments, output and exit codes. Python's standard library does the grouping and formatting; `defusedxml` is the only runtime dependency.

JUnit XML is a family of formats. This tool supports the documented testcase-level subset, not every producer extension. Retry markers are disclosed as warnings, not reconstructed into a pass/fail history. It does not calculate durations, inspect stack traces, infer a root cause, compare runs or verify that a producer reported every test. An error in one report stops the whole invocation.

MIT licensed. See [LICENSE](LICENSE). Private vulnerability reporting and data-handling boundaries are described in [SECURITY.md](SECURITY.md).
