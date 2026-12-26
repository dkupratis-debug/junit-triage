"""Parse JUnit testcase outcomes without exporting diagnostic bodies."""

from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

MAX_BYTES = 10 * 1024 * 1024
MAX_ELEMENTS = 100_000
MAX_DEPTH = 64
MAX_LABEL_LENGTH = 1024
MAX_METADATA_BYTES = 1024 * 1024
OUTCOMES = ("passed", "failure", "error", "skipped", "unknown")
RETRY_TAGS = {"flakyFailure", "flakyError", "rerunFailure", "rerunError"}


class ReportError(ValueError):
    """An input cannot be summarized safely and unambiguously."""


def label(value: str) -> str:
    """Make control characters visible rather than emitting terminal controls."""
    if len(value) > MAX_LABEL_LENGTH:
        raise ReportError(f"metadata label exceeds {MAX_LABEL_LENGTH} characters")
    return "".join(
        f"\\u{ord(character):04x}"
        if unicodedata.category(character) in {"Cc", "Cf", "Cs"}
        else character
        for character in value
    )


def tag(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


@dataclass(frozen=True)
class Case:
    source: str
    suite: tuple[str, ...]
    classname: str
    name: str
    outcome: str
    types: tuple[str, ...]

    def reference(self) -> dict:
        return {
            "source": self.source,
            "suite": list(self.suite),
            "classname": self.classname,
            "name": self.name,
        }


def _case(element: Element, source: str, suite: tuple[str, ...], warnings: list) -> Case:
    children = list(element)
    kinds = {tag(child) for child in children}
    present = kinds & {"error", "failure", "skipped"}
    name = label(element.get("name", "(unnamed test)"))
    outcome = next((kind for kind in ("error", "failure", "skipped") if kind in present), "passed")
    if len(present) > 1:
        warnings.append(
            {
                "source": source,
                "code": "conflicting-outcomes",
                "message": f"Test {name!r} has conflicting outcomes; counted as {outcome}.",
            }
        )
    if kinds & RETRY_TAGS:
        warnings.append(
            {
                "source": source,
                "code": "retry-extension",
                "message": f"Test {name!r} has retry/flaky markers; "
                "attempt history is not interpreted.",
            }
        )
        if not present:
            outcome = "unknown"
    if not present and element.get("status") not in {None, "run"}:
        outcome = "unknown"
        warnings.append(
            {
                "source": source,
                "code": "unsupported-status",
                "message": f"Test {name!r} has an unsupported status attribute; "
                "counted as unknown.",
            }
        )
    types = (
        tuple(
            sorted(
                {
                    label(child.get("type", "(unspecified)")) or "(unspecified)"
                    for child in children
                    if tag(child) == outcome
                }
            )
        )
        if outcome in {"failure", "error"}
        else ()
    )
    return Case(source, suite, label(element.get("classname", "")), name, outcome, types)


def _parse(path: Path) -> tuple[list[Case], dict, list[dict]]:
    source = label(path.name)
    try:
        # A bounded read also catches a file that grows after a stat check.
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except OSError:
        raise ReportError(f"{source}: cannot read input file") from None
    if len(raw) > MAX_BYTES:
        raise ReportError(f"{source}: input exceeds {MAX_BYTES} bytes")
    try:
        root = ElementTree.fromstring(
            raw, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
    except DefusedXmlException:
        raise ReportError(
            f"{source}: DTDs, entities and external references are forbidden"
        ) from None
    except ParseError as error:
        line, column = error.position
        raise ReportError(f"{source}: malformed XML at line {line}, column {column}") from None
    except (LookupError, ValueError):
        # Expat may reject an unknown/unsupported codec outside ParseError.
        # Codec names originate in untrusted XML, so do not echo the exception.
        raise ReportError(f"{source}: unsupported or invalid XML encoding") from None
    if tag(root) not in {"testsuite", "testsuites"}:
        raise ReportError(f"{source}: root must be testsuite or testsuites")

    cases: list[Case] = []
    warnings: list[dict] = []
    suites: list[tuple[Element, int, int]] = []
    # Record subtree case counts with postorder events, without recursive calls.
    stack = [(root, (), 0, False)]
    starts: dict[int, int] = {}
    elements = 0
    suite_count = 0
    while stack:
        element, suite, depth, leaving = stack.pop()
        kind = tag(element)
        if leaving:
            if kind in {"testsuite", "testsuites"}:
                suites.append((element, starts[id(element)], len(cases)))
            continue
        elements += 1
        if elements > MAX_ELEMENTS or depth > MAX_DEPTH:
            raise ReportError(f"{source}: XML exceeds element/depth limits")
        if kind == "testsuite":
            suite_count += 1
            suite = (*suite, label(element.get("name", "(unnamed suite)")))
        if kind in {"testsuite", "testsuites"}:
            if any(tag(child) in {"error", "failure", "skipped"} for child in element):
                raise ReportError(f"{source}: suite-level outcome markers are unsupported")
            starts[id(element)] = len(cases)
            stack.append((element, suite, depth, True))
        if kind == "testcase":
            if not suite:
                raise ReportError(f"{source}: testcase must be inside a testsuite")
            cases.append(_case(element, source, suite, warnings))
            # Inspect descendants for limits and reject nested testcase/suite structures.
            descendants = [(child, depth + 1) for child in element]
            while descendants:
                child, child_depth = descendants.pop()
                elements += 1
                if elements > MAX_ELEMENTS or child_depth > MAX_DEPTH:
                    raise ReportError(f"{source}: XML exceeds element/depth limits")
                if tag(child) in {"testcase", "testsuite", "testsuites"}:
                    raise ReportError(
                        f"{source}: nested testcases/suites inside a testcase are invalid"
                    )
                descendants.extend((item, child_depth + 1) for item in child)
            continue
        if kind not in {"testsuite", "testsuites"}:
            # Suite properties/output are metadata, never extra testcase containers.
            if any(
                tag(child) in {"testcase", "testsuite", "testsuites"} for child in element.iter()
            ):
                raise ReportError(f"{source}: unexpected container around testcase/suite")
        stack.extend((child, suite, depth + 1, False) for child in reversed(list(element)))

    for element, start, end in suites:
        outcomes = Counter(case.outcome for case in cases[start:end])
        actuals = {
            "tests": end - start,
            "failures": outcomes["failure"],
            "errors": outcomes["error"],
            "skipped": outcomes["skipped"],
        }
        for attribute, actual in actuals.items():
            declared = element.get(attribute)
            if declared is None:
                continue
            try:
                number = int(declared)
                if number < 0:
                    raise ValueError
            except ValueError:
                warnings.append(
                    {
                        "source": source,
                        "code": "invalid-reported-count",
                        "message": f"A suite has an invalid {attribute} attribute; "
                        "testcase outcomes are counted.",
                    }
                )
            else:
                if number != actual:
                    warnings.append(
                        {
                            "source": source,
                            "code": "reported-count-mismatch",
                            "message": f"A suite declares {attribute}={number}; "
                            f"observed count is {actual}.",
                        }
                    )
    if not cases:
        warnings.append(
            {"source": source, "code": "empty-report", "message": "No testcase elements found."}
        )
    return cases, {"name": source, "suites": suite_count, "tests": len(cases)}, warnings


def summarize(paths: list[Path]) -> dict:
    """Count each testcase once; repeated input paths are ignored, not repeated cases."""
    if not paths:
        raise ReportError("at least one report is required")
    cases: list[Case] = []
    sources: list[dict] = []
    warnings: list[dict] = []
    seen: set[Path] = set()
    metadata_bytes = 0
    for path in paths:
        try:
            canonical = path.resolve()
        except (OSError, RuntimeError):
            raise ReportError("cannot resolve an input path") from None
        if canonical in seen:
            continue
        seen.add(canonical)
        parsed, source, notes = _parse(canonical)
        # Account for repeated suite paths before creating exported case lists.
        # Fixed allowances also bound large collections of very short labels.
        metadata_bytes += 128 + len(source["name"].encode("utf-8"))
        for case in parsed:
            values = (case.source, *case.suite, case.classname, case.name, *case.types)
            metadata_bytes += 128 + sum(32 + len(value.encode("utf-8")) for value in values)
        for note in notes:
            metadata_bytes += 128 + sum(len(value.encode("utf-8")) for value in note.values())
        if metadata_bytes > MAX_METADATA_BYTES:
            raise ReportError(
                "report metadata exceeds the per-invocation budget; use smaller inputs"
            )
        cases.extend(parsed)
        sources.append(source)
        warnings.extend(notes)

    counts = Counter(case.outcome for case in cases)
    grouped: dict[tuple[str, tuple[str, ...]], list[Case]] = defaultdict(list)
    for case in cases:
        if case.outcome in {"failure", "error"}:
            grouped[case.outcome, case.types].append(case)
    groups = []
    for (outcome, types), members in sorted(grouped.items()):
        members.sort(key=lambda case: (case.source, case.suite, case.classname, case.name))
        groups.append(
            {
                "outcome": outcome,
                "types": list(types),
                "count": len(members),
                "cases": [case.reference() for case in members],
            }
        )
    return {
        "schema_version": 1,
        "summary": {
            "files": len(sources),
            "suites": sum(source["suites"] for source in sources),
            "tests": len(cases),
            **{key: counts[key] for key in OUTCOMES},
            "failure_groups": len(groups),
        },
        "sources": sorted(
            sources, key=lambda source: (source["name"], source["suites"], source["tests"])
        ),
        "groups": groups,
        "warnings": sorted(
            warnings, key=lambda note: (note["source"], note["code"], note["message"])
        ),
    }
