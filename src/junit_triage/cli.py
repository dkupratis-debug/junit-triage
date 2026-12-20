"""Command-line entry point; malformed input never produces partial output."""

import argparse
import sys
from pathlib import Path

from junit_triage import __version__
from junit_triage.render import as_json, as_markdown
from junit_triage.report import ReportError, summarize


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Summarize JUnit failures without copying raw diagnostics."
    )
    parser.add_argument(
        "reports", nargs="+", type=Path, help="JUnit XML files; directories are not scanned"
    )
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument(
        "--output", type=Path, help="write a NEW file; an existing file is never overwritten"
    )
    parser.add_argument(
        "--fail-on-findings",
        action="store_true",
        help="exit 1 for failures, errors or unknown outcomes",
    )
    parser.add_argument("--version", action="version", version=f"junit-triage {__version__}")
    args = parser.parse_args(argv)
    try:
        report = summarize(args.reports)
        output = as_json(report) if args.format == "json" else as_markdown(report)
        if args.output:
            try:
                with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(output)
            except FileExistsError:
                raise ReportError("output file already exists; choose a new path") from None
            except OSError:
                raise ReportError("cannot write output file") from None
        else:
            try:
                binary_stdout = getattr(sys.stdout, "buffer", None)
                if binary_stdout is not None:
                    binary_stdout.write(output.encode("utf-8"))
                    binary_stdout.flush()
                else:
                    sys.stdout.write(output)
                    sys.stdout.flush()
            except OSError:
                raise ReportError("cannot write output") from None
    except ReportError as error:
        print(f"junit-triage: {error}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
    counts = report["summary"]
    return int(
        args.fail_on_findings and any(counts[key] for key in ("failure", "error", "unknown"))
    )
