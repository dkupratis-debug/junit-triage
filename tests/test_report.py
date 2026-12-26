from pathlib import Path

import pytest

from junit_triage import report as module
from junit_triage.report import ReportError, summarize

FIXTURE = Path(__file__).parents[1] / "fixtures" / "synthetic.xml"


def xml(tmp_path, text, name="report.xml"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_synthetic_totals_groups_and_diagnostic_omission():
    result = summarize([FIXTURE])
    assert result["summary"] == {
        "files": 1,
        "suites": 3,
        "tests": 7,
        "passed": 3,
        "failure": 2,
        "error": 1,
        "skipped": 1,
        "unknown": 0,
        "failure_groups": 2,
    }
    assert [(g["outcome"], g["types"], g["count"]) for g in result["groups"]] == [
        ("error", ["TimeoutError"], 1),
        ("failure", ["AssertionError"], 2),
    ]
    assert result["warnings"] == []
    assert "SYNTHETIC_" not in str(result)
    assert str(FIXTURE.parent) not in str(result)


def test_nested_namespaced_suites_are_not_double_counted(tmp_path):
    path = xml(
        tmp_path,
        '<testsuites xmlns="urn:junit" tests="2"><testsuite name="outer" tests="2">'
        '<testcase name="a"/><testsuite name="inner" tests="1">'
        '<testcase name="b"><failure type="X"/></testcase></testsuite></testsuite></testsuites>',
    )
    result = summarize([path])
    assert result["summary"]["tests"] == 2
    assert result["groups"][0]["cases"][0]["suite"] == ["outer", "inner"]
    assert not result["warnings"]


def test_input_and_case_order_do_not_affect_output(tmp_path):
    first = xml(
        tmp_path,
        '<testsuite><testcase name="b"><failure type="X"/></testcase>'
        '<testcase name="a"><error type="Y"/></testcase></testsuite>',
        "a.xml",
    )
    second = xml(
        tmp_path,
        '<testsuite><testcase name="z"><failure type="X"/></testcase></testsuite>',
        "b.xml",
    )
    expected = summarize([first, second])
    assert summarize([second, first]) == expected
    first.write_text(
        '<testsuite><testcase name="a"><error type="Y"/></testcase>'
        '<testcase name="b"><failure type="X"/></testcase></testsuite>'
    )
    assert summarize([first, second]) == expected


def test_duplicate_paths_ignored_but_duplicate_cases_preserved(tmp_path):
    path = xml(
        tmp_path,
        '<testsuite><testcase name="repeat"><failure/></testcase>'
        '<testcase name="repeat"><failure/></testcase></testsuite>',
    )
    result = summarize([path, path.parent / "." / path.name])
    assert result["summary"]["files"] == 1
    assert result["summary"]["tests"] == 2
    assert result["groups"][0]["types"] == ["(unspecified)"]
    assert result["groups"][0]["count"] == 2


def test_multiple_failure_nodes_form_one_case_and_stable_signature(tmp_path):
    path = xml(
        tmp_path,
        '<testsuite><testcase><failure type="Z"/><failure type="A"/>'
        '<failure type="Z"/></testcase></testsuite>',
    )
    group = summarize([path])["groups"][0]
    assert group["types"] == ["A", "Z"]
    assert group["count"] == 1


@pytest.mark.parametrize(
    "markers,expected",
    [
        ("<failure/><error/><skipped/>", "error"),
        ("<failure/><skipped/>", "failure"),
    ],
)
def test_conflicting_outcomes_warn_instead_of_claiming_pass(tmp_path, markers, expected):
    result = summarize([xml(tmp_path, f"<testsuite><testcase>{markers}</testcase></testsuite>")])
    assert result["summary"][expected] == 1
    assert result["summary"]["passed"] == 0
    assert result["warnings"][0]["code"] == "conflicting-outcomes"


@pytest.mark.parametrize("marker", ["flakyFailure", "flakyError", "rerunFailure", "rerunError"])
def test_retry_extensions_without_final_outcome_are_unknown(tmp_path, marker):
    result = summarize([xml(tmp_path, f"<testsuite><testcase><{marker}/></testcase></testsuite>")])
    assert result["summary"]["unknown"] == 1
    assert result["warnings"][0]["code"] == "retry-extension"


@pytest.mark.parametrize("attribute", ["", ' status="run"'])
def test_absent_or_exact_run_status_attribute_preserves_implicit_pass(tmp_path, attribute):
    result = summarize([xml(tmp_path, f"<testsuite><testcase{attribute}/></testsuite>")])
    assert result["summary"]["tests"] == result["summary"]["passed"] == 1
    assert result["summary"]["unknown"] == 0
    assert result["warnings"] == []


@pytest.mark.parametrize("status", ["notrun", "unexpected", "", "RUN", " run ", "passed"])
def test_other_status_attributes_are_unknown_without_inventing_cases(tmp_path, status):
    result = summarize(
        [xml(tmp_path, f'<testsuite tests="1"><testcase status="{status}"/></testsuite>')]
    )
    summary = result["summary"]
    assert summary["tests"] == summary["unknown"] == 1
    assert summary["passed"] == summary["failure"] == summary["error"] == summary["skipped"] == 0
    assert result["groups"] == []
    assert [note["code"] for note in result["warnings"]] == ["unsupported-status"]


def test_unsupported_status_attribute_is_not_exported(tmp_path):
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite><testcase name="safe" status="SYNTHETIC_PRIVATE_STATUS">'
                "<system-out>SYNTHETIC_PRIVATE_OUTPUT</system-out></testcase></testsuite>",
            )
        ]
    )
    assert result["summary"]["unknown"] == 1
    assert result["warnings"][0]["code"] == "unsupported-status"
    assert "SYNTHETIC_PRIVATE" not in str(result)


@pytest.mark.parametrize("marker", ["failure", "error", "skipped"])
def test_explicit_child_outcomes_take_precedence_over_status_attribute(tmp_path, marker):
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite><testcase status="SYNTHETIC_PRIVATE_STATUS">'
                f'<{marker} type="ExampleType" message="SYNTHETIC_PRIVATE_MESSAGE">'
                f"SYNTHETIC_PRIVATE_BODY</{marker}></testcase></testsuite>",
            )
        ]
    )
    assert result["summary"]["tests"] == result["summary"][marker] == 1
    assert result["summary"]["passed"] == result["summary"]["unknown"] == 0
    assert result["warnings"] == []
    assert "SYNTHETIC_PRIVATE" not in str(result)


@pytest.mark.parametrize("marker", ["failure", "error", "skipped"])
@pytest.mark.parametrize("placement", ["with-case", "empty-suite", "root", "nested-namespaced"])
def test_suite_level_outcomes_fail_closed_without_exporting_diagnostics(
    tmp_path, marker, placement
):
    outcome = (
        f'<{marker} type="SYNTHETIC_PRIVATE_TYPE" message="SYNTHETIC_PRIVATE_MESSAGE">'
        f"SYNTHETIC_PRIVATE_BODY</{marker}>"
    )
    if placement == "with-case":
        body = f'<testsuite><testcase name="ordinary"/>{outcome}</testsuite>'
    elif placement == "empty-suite":
        body = f"<testsuite>{outcome}</testsuite>"
    elif placement == "root":
        body = f"<testsuites>{outcome}</testsuites>"
    else:
        body = f'<testsuites xmlns="urn:junit"><testsuite>{outcome}</testsuite></testsuites>'
    with pytest.raises(ReportError) as error:
        summarize([xml(tmp_path, body)])
    assert str(error.value) == "report.xml: suite-level outcome markers are unsupported"
    assert "SYNTHETIC_PRIVATE" not in str(error.value)


def test_outcome_like_diagnostic_children_are_still_ignored(tmp_path):
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite><testcase name="ordinary"/>'
                "<system-out><![CDATA[<error>SYNTHETIC_PRIVATE_CDATA</error>]]></system-out>"
                "<system-err><failure>SYNTHETIC_PRIVATE_BODY</failure></system-err>"
                '<properties><property name="example"><skipped/></property></properties>'
                "</testsuite>",
            )
        ]
    )
    assert result["summary"]["tests"] == result["summary"]["passed"] == 1
    assert result["warnings"] == []
    assert "SYNTHETIC_PRIVATE" not in str(result)


def test_misleading_declared_counts_do_not_replace_actuals(tmp_path):
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite tests="100" failures="0" errors="invalid" skipped="-1">'
                "<testcase><failure/></testcase></testsuite>",
            )
        ]
    )
    assert result["summary"]["tests"] == result["summary"]["failure"] == 1
    assert len(result["warnings"]) == 4
    assert {note["code"] for note in result["warnings"]} == {
        "invalid-reported-count",
        "reported-count-mismatch",
    }


def test_empty_report_warns(tmp_path):
    result = summarize([xml(tmp_path, "<testsuites/>")])
    assert result["summary"]["tests"] == 0
    assert result["warnings"][0]["code"] == "empty-report"


@pytest.mark.parametrize(
    "body",
    [
        "<testsuite>",
        "<wrong/>",
        "<testsuites><testcase/></testsuites>",
        "<testsuite><testcase><testcase/></testcase></testsuite>",
        "<testsuite><extension><testcase/></extension></testsuite>",
        "<!DOCTYPE testsuite><testsuite/>",
        '<!DOCTYPE testsuite [<!ENTITY leak "SYNTHETIC_PRIVATE">]><testsuite>&leak;</testsuite>',
        '<!DOCTYPE testsuite SYSTEM "https://example.com/external.dtd"><testsuite/>',
    ],
)
def test_invalid_or_unsafe_xml_is_rejected(tmp_path, body):
    with pytest.raises(ReportError) as error:
        summarize([xml(tmp_path, body)])
    assert "SYNTHETIC_PRIVATE" not in str(error.value)
    assert "external.dtd" not in str(error.value)


def test_size_limit_uses_bounded_read(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_BYTES", 20)
    with pytest.raises(ReportError, match="exceeds 20 bytes"):
        summarize([xml(tmp_path, "<testsuite>" + " " * 20 + "</testsuite>")])


def test_depth_limit_applies_inside_diagnostics(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_DEPTH", 2)
    with pytest.raises(ReportError, match="depth limits"):
        summarize(
            [xml(tmp_path, "<testsuite><testcase><failure><x/></failure></testcase></testsuite>")]
        )


def test_element_limit_applies_inside_ignored_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_ELEMENTS", 3)
    with pytest.raises(ReportError, match="element/depth"):
        summarize(
            [
                xml(
                    tmp_path,
                    "<testsuite><properties><property/><property/></properties></testsuite>",
                )
            ]
        )


def test_long_labels_rejected_and_control_characters_visible(tmp_path):
    with pytest.raises(ReportError, match="label exceeds"):
        summarize([xml(tmp_path, f'<testsuite name="{"a" * 1025}"/>')])
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite><testcase name="safe&#10;&#x202e;name">'
                "<failure/></testcase></testsuite>",
            )
        ]
    )
    name = result["groups"][0]["cases"][0]["name"]
    assert name == r"safe\u000a\u202ename"


def test_no_inputs_missing_file_and_directory(tmp_path):
    for paths in ([], [tmp_path / "missing.xml"], [tmp_path]):
        with pytest.raises(ReportError):
            summarize(paths)


def test_output_like_xml_in_cdata_is_never_a_testcase(tmp_path):
    result = summarize(
        [
            xml(
                tmp_path,
                '<testsuite><testcase name="pass"/><system-out>'
                '<![CDATA[<testcase name="fake"/>]]></system-out></testsuite>',
            )
        ]
    )
    assert result["summary"]["tests"] == result["summary"]["passed"] == 1


@pytest.mark.parametrize("exception", [OSError, RuntimeError])
def test_unresolvable_paths_have_sanitized_errors(tmp_path, monkeypatch, exception):
    def fail_resolve(self):
        raise exception("SYNTHETIC_PRIVATE_PATH")

    monkeypatch.setattr(Path, "resolve", fail_resolve)
    with pytest.raises(ReportError, match="^cannot resolve an input path$"):
        summarize([tmp_path / "report.xml"])


def test_supported_utf16_document_keeps_unicode_labels(tmp_path):
    path = tmp_path / "utf16.xml"
    path.write_bytes(
        (
            '<?xml version="1.0" encoding="utf-16"?><testsuite name="caf\u00e9">'
            '<testcase name="unicode"><failure type="AssertionError"/></testcase>'
            "</testsuite>"
        ).encode("utf-16")
    )
    result = summarize([path])
    assert result["summary"]["failure"] == 1
    assert result["groups"][0]["cases"][0]["suite"] == ["caf\u00e9"]


def test_metadata_budget_bounds_repeated_nested_suite_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_METADATA_BYTES", 2500)
    prefix = '<testsuite name="' + "a" * 100 + '">'
    cases = '<testcase name="case"><failure type="AssertionError"/></testcase>' * 4
    path = xml(tmp_path, prefix * 5 + cases + "</testsuite>" * 5)
    with pytest.raises(ReportError, match="per-invocation budget"):
        summarize([path])


def test_metadata_budget_is_shared_across_input_files(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_METADATA_BYTES", 600)
    first = xml(tmp_path, "<testsuite><testcase/></testsuite>", "one.xml")
    second = xml(tmp_path, "<testsuite><testcase/></testsuite>", "two.xml")
    assert summarize([first])["summary"]["tests"] == 1
    with pytest.raises(ReportError, match="per-invocation budget"):
        summarize([first, second])
