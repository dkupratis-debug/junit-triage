"""Stable, escaped text outputs. Raw XML diagnostics never enter this layer."""

import html
import json


def as_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _cell(value: str) -> str:
    escaped = html.escape(value)
    for character in "\\`*_[]()!|~":
        escaped = escaped.replace(character, f"&#{ord(character)};")
    return "<code>" + escaped + "</code>"


def as_markdown(report: dict) -> str:
    summary = report["summary"]
    lines = [
        "# JUnit triage summary",
        "",
        f"Reports: {summary['files']} · Suites: {summary['suites']} · Tests: {summary['tests']}",
        "",
        "| Passed | Failures | Errors | Skipped | Unknown |",
        "| ---: | ---: | ---: | ---: | ---: |",
        f"| {summary['passed']} | {summary['failure']} | {summary['error']} "
        f"| {summary['skipped']} | {summary['unknown']} |",
        "",
        "Raw failure text, stdout, stderr, properties and full input paths are omitted.",
        "",
    ]
    if not report["groups"]:
        lines.extend(
            [
                "No failure/error groups found. Check warnings and unknown counts "
                "before treating this as a clean run.",
                "",
            ]
        )
    for group in report["groups"]:
        signature = ", ".join(_cell(kind) for kind in group["types"])
        unit = "test" if group["count"] == 1 else "tests"
        lines.extend(
            [
                f"## {group['outcome'].title()}: {signature} ({group['count']} {unit})",
                "",
                "| Report | Suite | Class | Test |",
                "| --- | --- | --- | --- |",
            ]
        )
        for case in group["cases"]:
            values = (case["source"], " / ".join(case["suite"]), case["classname"], case["name"])
            lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
        lines.append("")
    if report["warnings"]:
        lines.extend(["## Warnings", ""])
        for note in report["warnings"]:
            lines.append(f"- {_cell(note['source'])}: {_cell(note['message'])}")
        lines.append("")
    return "\n".join(lines)
