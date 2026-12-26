"""Command-line entry point; malformed input never produces partial output."""

import argparse
import os
import sys
import tempfile
from pathlib import Path

from junit_triage import __version__
from junit_triage.render import as_json, as_markdown
from junit_triage.report import ReportError, summarize


def _discard_failed_stdout() -> None:
    """Prevent buffered output from failing again during interpreter shutdown."""
    if sys.stdout is not sys.__stdout__:
        # An embedded caller owns its replacement stream and may keep using it.
        return
    try:
        descriptor = sys.stdout.fileno()
    except (AttributeError, OSError, ValueError):
        # Embedded callers may provide a stream without an OS descriptor.
        return
    try:
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), descriptor)
    except OSError:
        # Preserve the original sanitized output error if cleanup is unavailable.
        pass


def _write_new_output(destination: Path, output: str) -> None:
    temporary = None
    published = False
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".junit-triage-",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(output)
            stream.flush()
        # An exclusive hard link publishes only complete, closed output. Unlike
        # replace/rename, it never overwrites a destination created by a racing writer.
        os.link(temporary, destination)
        published = True
    except FileExistsError:
        raise ReportError("output file already exists; choose a new path") from None
    except (OSError, UnicodeEncodeError):
        raise ReportError("cannot write output file") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                # Publication is already complete; a leftover temporary name does
                # not make the report missing. Never remove the destination.
                if published:
                    print(
                        "junit-triage: report written; cannot remove temporary output file",
                        file=sys.stderr,
                    )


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
    parser.add_argument(
        "--fail-on-warnings",
        action="store_true",
        help="exit 1 for report warnings, after generating the report",
    )
    parser.add_argument("--version", action="version", version=f"junit-triage {__version__}")
    args = parser.parse_args(argv)
    try:
        report = summarize(args.reports)
        output = as_json(report) if args.format == "json" else as_markdown(report)
        if args.output:
            _write_new_output(args.output, output)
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
                _discard_failed_stdout()
                raise ReportError("cannot write output") from None
            except UnicodeEncodeError:
                raise ReportError("cannot write output") from None
    except ReportError as error:
        print(f"junit-triage: {error}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
    counts = report["summary"]
    return int(
        (args.fail_on_findings and any(counts[key] for key in ("failure", "error", "unknown")))
        or (args.fail_on_warnings and bool(report["warnings"]))
    )
