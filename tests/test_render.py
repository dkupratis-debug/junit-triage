from junit_triage.render import as_markdown
from junit_triage.report import summarize


def test_comma_in_one_type_does_not_look_like_two_types(tmp_path):
    source = tmp_path / "report.xml"
    source.write_text(
        '<testsuite><testcase name="single"><failure type="AssertionError, TimeoutError"/>'
        '</testcase><testcase name="multiple"><failure type="TimeoutError"/>'
        '<failure type="AssertionError"/></testcase></testsuite>',
        encoding="utf-8",
    )
    report = summarize([source])
    assert report["summary"]["failure_groups"] == 2
    text = as_markdown(report)
    assert "## Failure: <code>AssertionError, TimeoutError</code> (1 test)" in text
    assert "## Failure: <code>AssertionError</code>, <code>TimeoutError</code> (1 test)" in text


def test_each_type_in_a_group_is_escaped_separately(tmp_path):
    source = tmp_path / "report.xml"
    source.write_text(
        '<testsuite><testcase><error type="&lt;script&gt;"/>'
        '<error type="[link](target)|"/></testcase></testsuite>',
        encoding="utf-8",
    )
    text = as_markdown(summarize([source]))
    assert "<script>" not in text
    assert "[link](target)|" not in text
    assert "<code>&lt;script&gt;</code>" in text
    assert "<code>&#91;link&#93;&#40;target&#41;&#124;</code>" in text
