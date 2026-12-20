import json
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
