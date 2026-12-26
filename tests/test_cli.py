import io
import json
import os
from pathlib import Path

import pytest

from junit_triage.cli import main
from junit_triage.render import as_markdown
from junit_triage.report import summarize

FIXTURE = Path(__file__).parents[1] / "fixtures" / "synthetic.xml"


def test_json_mode_and_default_success_exit(capsys):
    assert main([str(FIXTURE), "--format", "json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["summary"]["tests"] == 7
    assert not captured.err


def test_fail_on_findings_still_produces_report(capsys):
    assert main([str(FIXTURE), "--fail-on-findings"]) == 1
    assert "JUnit triage summary" in capsys.readouterr().out


def test_malformed_later_file_does_not_emit_partial_report(tmp_path, capsys):
    broken = tmp_path / "bad.xml"
    broken.write_text("<testsuite>")
    assert main([str(FIXTURE), str(broken)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "malformed XML" in captured.err


def test_new_output_file_and_refusal_to_overwrite(tmp_path, capsys):
    path = tmp_path / "triage.json"
    args = [str(FIXTURE), "--format", "json", "--output", str(path)]
    assert main(args) == 0
    original = path.read_bytes()
    assert json.loads(original)["schema_version"] == 1
    assert json.loads(original)["summary"]["tests"] == 7
    assert list(tmp_path.iterdir()) == [path]
    assert main(args) == 2
    assert path.read_bytes() == original
    assert "already exists" in capsys.readouterr().err


def test_output_path_failure_is_sanitized(tmp_path, capsys):
    assert main([str(FIXTURE), "--output", str(tmp_path / "absent" / "private-name.md")]) == 2
    captured = capsys.readouterr()
    assert captured.err == "junit-triage: cannot write output file\n"


def test_markdown_escapes_untrusted_labels_and_omits_diagnostics(tmp_path):
    path = tmp_path / "report.xml"
    path.write_text(
        '<testsuite name="&lt;script&gt;|suite"><testcase name="[link](evil)|`x`">'
        '<failure type="&lt;img src=x&gt;" message="DO_NOT_EXPORT">'
        "PRIVATE_TRACE</failure></testcase></testsuite>"
    )
    text = as_markdown(summarize([path]))
    assert "<script>" not in text and "<img src=x>" not in text
    assert "&lt;script&gt;&#124;suite" in text
    assert "DO_NOT_EXPORT" not in text and "PRIVATE_TRACE" not in text
    assert "[link](evil)" not in text and "`x`" not in text


@pytest.mark.parametrize(
    "body,exit_code",
    [
        ("<testsuite><testcase/></testsuite>", 0),
        ("<testsuite><testcase><skipped/></testcase></testsuite>", 0),
        ("<testsuite><testcase><flakyFailure/></testcase></testsuite>", 1),
    ],
)
def test_findings_exit_code_for_other_outcomes(tmp_path, capsys, body, exit_code):
    path = tmp_path / "report.xml"
    path.write_text(body)
    assert main([str(path), "--fail-on-findings"]) == exit_code
    assert capsys.readouterr().out


def test_module_version(capsys):
    with pytest.raises(SystemExit) as result:
        main(["--version"])
    assert result.value.code == 0
    assert capsys.readouterr().out == "junit-triage 0.1.0\n"


@pytest.mark.parametrize("encoding", ["SYNTHETIC_PRIVATE_CODEC", "utf-32"])
def test_encoding_declarations_fail_without_leaking_input(tmp_path, capsys, encoding):
    path = tmp_path / "encoding.xml"
    path.write_bytes(
        f'<?xml version="1.0" encoding="{encoding}"?>'
        '<testsuite name="SYNTHETIC_PRIVATE_LABEL"/>'.encode("ascii")
    )
    assert main([str(path), "--format", "json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ("junit-triage: encoding.xml: unsupported or invalid XML encoding\n")
    assert encoding not in captured.err
    assert "SYNTHETIC_PRIVATE_LABEL" not in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("failing_operation", ["write", "flush"])
def test_stdout_failures_are_sanitized(monkeypatch, capsys, failing_operation):
    class BrokenBuffer:
        def write(self, data):
            if failing_operation == "write":
                raise OSError("SYNTHETIC_PRIVATE_OUTPUT_PATH")

        def flush(self):
            if failing_operation == "flush":
                raise OSError("SYNTHETIC_PRIVATE_OUTPUT_PATH")

    class BrokenStdout:
        buffer = BrokenBuffer()

    with monkeypatch.context() as patch:
        patch.setattr("sys.stdout", BrokenStdout())
        assert main([str(FIXTURE)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output\n"


def test_embedded_output_error_does_not_take_over_callers_descriptor(tmp_path, monkeypatch, capsys):
    destination = tmp_path / "host-output.txt"
    with destination.open("wb", buffering=0) as host:

        class EmbeddedStdout:
            def fileno(self):
                return host.fileno()

            def write(self, text):
                raise OSError("synthetic temporary output failure")

        host.write(b"before\n")
        with monkeypatch.context() as patch:
            patch.setattr("sys.stdout", EmbeddedStdout())
            assert main([str(FIXTURE)]) == 2
        host.write(b"after\n")
    assert destination.read_bytes() == b"before\nafter\n"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output\n"


@pytest.mark.parametrize("failing_operation", ["write", "flush"])
def test_text_stdout_encoding_failure_is_sanitized(
    tmp_path, monkeypatch, capsys, failing_operation
):
    report = tmp_path / "unicode.xml"
    report.write_text(
        '<testsuite><testcase name="caf\u00e9"><failure type="AssertionError"/>'
        "</testcase></testsuite>",
        encoding="utf-8",
    )

    class TextOnlyStdout:
        def write(self, text):
            if failing_operation == "write":
                text.encode("ascii")
            return len(text)

        def flush(self):
            if failing_operation == "flush":
                "\u00e9".encode("ascii")

    with monkeypatch.context() as patch:
        patch.setattr("sys.stdout", TextOnlyStdout())
        assert main([str(report)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output\n"


@pytest.mark.parametrize("failing_operation", ["write", "flush", "close"])
def test_failed_file_write_does_not_publish_partial_destination(
    tmp_path, monkeypatch, capsys, failing_operation
):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    destination = output_dir / "triage.md"
    original_open = io.open

    class FailingWriter:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def write(self, data):
            if failing_operation == "write":
                self.stream.write(data[:17])
                self.stream.flush()
                raise OSError("SYNTHETIC_PRIVATE_WRITE_FAILURE")
            return self.stream.write(data)

        def flush(self):
            self.stream.flush()
            if failing_operation == "flush":
                raise OSError("SYNTHETIC_PRIVATE_FLUSH_FAILURE")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            result = self.stream.__exit__(*args)
            if failing_operation == "close":
                raise OSError("SYNTHETIC_PRIVATE_CLOSE_FAILURE")
            return result

    def failing_open(file, mode="r", *args, **kwargs):
        stream = original_open(file, mode, *args, **kwargs)
        return FailingWriter(stream) if "w" in mode or "x" in mode else stream

    with monkeypatch.context() as patch:
        patch.setattr(io, "open", failing_open)
        assert main([str(FIXTURE), "--output", str(destination)]) == 2
    assert not destination.exists(), "a failed write must not leave a partial report"
    assert list(output_dir.iterdir()) == [], "temporary output should be cleaned up"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output file\n"


def test_failed_publication_leaves_no_destination_or_temporary_file(tmp_path, monkeypatch, capsys):
    destination = tmp_path / "triage.json"

    def unsupported_link(*_args, **_kwargs):
        raise OSError("SYNTHETIC_PRIVATE_UNSUPPORTED_FILESYSTEM")

    monkeypatch.setattr(os, "link", unsupported_link)
    assert main([str(FIXTURE), "--format", "json", "--output", str(destination)]) == 2
    assert list(tmp_path.iterdir()) == []
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output file\n"


def test_racing_writer_keeps_its_destination_intact(tmp_path, monkeypatch, capsys):
    destination = tmp_path / "triage.json"
    other_report = b"ANOTHER_WRITERS_EXISTING_REPORT"
    original_link = os.link

    def racing_link(source, target, **kwargs):
        destination.write_bytes(other_report)
        original_link(source, target, **kwargs)

    monkeypatch.setattr(os, "link", racing_link)
    assert main([str(FIXTURE), "--format", "json", "--output", str(destination)]) == 2
    assert destination.read_bytes() == other_report
    assert list(tmp_path.iterdir()) == [destination]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: output file already exists; choose a new path\n"


@pytest.mark.parametrize("fail_on_findings,expected_exit", [(False, 0), (True, 1)])
def test_cleanup_failure_after_publication_preserves_report_and_exit_status(
    tmp_path, monkeypatch, capsys, fail_on_findings, expected_exit
):
    destination = tmp_path / "triage.json"
    original_unlink = Path.unlink

    def failing_cleanup(path, *args, **kwargs):
        if path.parent == tmp_path and path.name.startswith(".junit-triage-"):
            raise OSError("SYNTHETIC_PRIVATE_CLEANUP_FAILURE")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", failing_cleanup)
    args = [str(FIXTURE), "--format", "json", "--output", str(destination)]
    if fail_on_findings:
        args.append("--fail-on-findings")
    assert main(args) == expected_exit
    assert json.loads(destination.read_bytes())["summary"]["tests"] == 7
    leftovers = [path for path in tmp_path.iterdir() if path != destination]
    assert len(leftovers) == 1
    assert leftovers[0].read_bytes() == destination.read_bytes()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: report written; cannot remove temporary output file\n"


@pytest.mark.parametrize(
    "body,warning_code",
    [
        ("<testsuite/>", "empty-report"),
        ('<testsuite tests="2"><testcase/></testsuite>', "reported-count-mismatch"),
    ],
)
def test_warning_only_reports_fail_only_when_requested(tmp_path, capsys, body, warning_code):
    source = tmp_path / "report.xml"
    source.write_text(body, encoding="utf-8")
    for flags, expected_exit in [
        ([], 0),
        (["--fail-on-findings"], 0),
        (["--fail-on-warnings"], 1),
        (["--fail-on-findings", "--fail-on-warnings"], 1),
    ]:
        assert main([str(source), "--format", "json", *flags]) == expected_exit
        captured = capsys.readouterr()
        report = json.loads(captured.out)
        assert warning_code in {warning["code"] for warning in report["warnings"]}
        assert not any(report["summary"][key] for key in ("failure", "error", "unknown"))
        assert not captured.err


@pytest.mark.parametrize(
    "body,flags,expected_exit",
    [
        ("<testsuite><testcase/></testsuite>", ["--fail-on-warnings"], 0),
        (
            "<testsuite><testcase/></testsuite>",
            ["--fail-on-findings", "--fail-on-warnings"],
            0,
        ),
        (
            "<testsuite><testcase><failure/></testcase></testsuite>",
            ["--fail-on-warnings"],
            0,
        ),
        (
            "<testsuite><testcase><failure/></testcase></testsuite>",
            ["--fail-on-findings", "--fail-on-warnings"],
            1,
        ),
    ],
)
def test_warning_and_findings_flags_are_independent(tmp_path, capsys, body, flags, expected_exit):
    source = tmp_path / "report.xml"
    source.write_text(body, encoding="utf-8")
    assert main([str(source), "--format", "json", *flags]) == expected_exit
    captured = capsys.readouterr()
    assert json.loads(captured.out)["warnings"] == []
    assert not captured.err


def test_fail_on_warnings_still_publishes_complete_output(tmp_path, capsys):
    source = tmp_path / "empty.xml"
    source.write_text("<testsuite/>", encoding="utf-8")
    destination = tmp_path / "triage.json"
    assert (
        main([str(source), "--format", "json", "--output", str(destination), "--fail-on-warnings"])
        == 1
    )
    report = json.loads(destination.read_bytes())
    assert report["schema_version"] == 1
    assert report["summary"]["tests"] == 0
    assert [warning["code"] for warning in report["warnings"]] == ["empty-report"]
    assert set(tmp_path.iterdir()) == {source, destination}
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


def test_malformed_input_takes_precedence_over_both_exit_flags(tmp_path, capsys):
    source = tmp_path / "broken.xml"
    source.write_text("<testsuite>", encoding="utf-8")
    destination = tmp_path / "triage.json"
    assert (
        main(
            [str(source), "--output", str(destination), "--fail-on-findings", "--fail-on-warnings"]
        )
        == 2
    )
    assert not destination.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "malformed XML" in captured.err


def test_output_failure_takes_precedence_over_warning_exit(tmp_path, capsys):
    source = tmp_path / "empty.xml"
    source.write_text("<testsuite/>", encoding="utf-8")
    destination = tmp_path / "absent" / "triage.json"
    assert (
        main(
            [str(source), "--output", str(destination), "--fail-on-findings", "--fail-on-warnings"]
        )
        == 2
    )
    assert not destination.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: cannot write output file\n"
