import json

from junit_triage.cli import main


def test_suite_failure_in_later_file_cannot_publish_a_partial_clean_report(tmp_path, capsys):
    good = tmp_path / "first.xml"
    good.write_text("<testsuite><testcase/></testsuite>", encoding="utf-8")
    bad = tmp_path / "second.xml"
    bad.write_text(
        '<testsuite><error message="PRIVATE_DIAGNOSTIC">PRIVATE_BODY</error>'
        "<testcase/></testsuite>",
        encoding="utf-8",
    )
    output = tmp_path / "report.json"
    result = main([str(good), str(bad), "--format", "json", "--output", str(output)])
    assert result == 2
    assert not output.exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "junit-triage: second.xml: suite-level outcome markers are unsupported\n"


def test_notrun_status_is_an_unknown_finding_at_the_cli_boundary(tmp_path, capsys):
    source = tmp_path / "notrun.xml"
    source.write_text('<testsuite><testcase status="notrun"/></testsuite>', encoding="utf-8")
    assert main([str(source), "--format", "json", "--fail-on-findings"]) == 1
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["summary"]["unknown"] == 1
    assert report["summary"]["passed"] == 0
    assert report["warnings"][0]["code"] == "unsupported-status"
    assert not captured.err
