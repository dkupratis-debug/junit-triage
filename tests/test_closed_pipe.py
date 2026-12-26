"""Check process exit, including Python's final flush of buffered stdout."""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("unbuffered", [False, True])
@pytest.mark.parametrize("case_count", [1, 1000])
@pytest.mark.parametrize("output_format", ["markdown", "json"])
def test_real_closed_pipe_keeps_sanitized_output_error(
    tmp_path, unbuffered, case_count, output_format
):
    report = tmp_path / "fictional.xml"
    report.write_text(
        '<testsuite name="fictional">'
        + "".join(
            f'<testcase name="case-{index}"><failure type="AssertionError"/></testcase>'
            for index in range(case_count)
        )
        + "</testsuite>",
        encoding="utf-8",
    )
    read_descriptor, write_descriptor = os.pipe()
    os.close(read_descriptor)
    environment = os.environ.copy()
    environment.pop("PYTHONUNBUFFERED", None)
    try:
        result = subprocess.run(
            [
                sys.executable,
                *(["-u"] if unbuffered else []),
                "-m",
                "junit_triage",
                str(report),
                "--format",
                output_format,
                "--fail-on-findings",
            ],
            stdout=write_descriptor,
            stderr=subprocess.PIPE,
            env=environment,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
    finally:
        os.close(write_descriptor)
    assert result.returncode == 2
    assert result.stderr == "junit-triage: cannot write output\n"
