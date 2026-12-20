"""Exercise XML emitted by a real producer instead of only hand-written fixtures."""

import subprocess
import sys

from junit_triage.report import summarize


def test_real_pytest_report_preserves_outcome_totals(tmp_path):
    source = tmp_path / "test_synthetic_producer.py"
    source.write_text(
        "import pytest\n"
        "def test_pass(): assert True\n"
        "def test_failure(): assert False, 'SYNTHETIC_PRIVATE_DETAIL'\n"
        "@pytest.mark.skip(reason='synthetic skip')\n"
        "def test_skip(): pass\n"
        "@pytest.fixture\n"
        "def broken_setup(): raise RuntimeError('SYNTHETIC_SETUP_DETAIL')\n"
        "def test_error(broken_setup): pass\n",
        encoding="utf-8",
    )
    xml = tmp_path / "pytest.xml"
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", str(source), "--junitxml", str(xml), "-q"],
        cwd=tmp_path,
        capture_output=True,
        timeout=30,
    )
    assert completed.returncode == 1
    report = summarize([xml])
    assert report["summary"]["tests"] == 4
    assert [report["summary"][name] for name in ("passed", "failure", "error", "skipped")] == [
        1,
        1,
        1,
        1,
    ]
    assert not report["warnings"]
    assert "SYNTHETIC_PRIVATE_DETAIL" not in str(report)
    assert "SYNTHETIC_SETUP_DETAIL" not in str(report)
