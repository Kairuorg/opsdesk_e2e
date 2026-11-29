"""Lab markers: tests that are *expected* to fail in the start version.

A test carrying one of these markers belongs to a student task. Any failing
test WITHOUT one of these markers is an unexpected regression.
"""

from __future__ import annotations

from collections.abc import Iterable

LAB_MARKERS: dict[str, str] = {
    "ops201": "OPS-201 severity filter (Day 3 · S4)",
    "lab_d3_s2": "Permissions & dependency policy (Day 3 · S2)",
    "lab_d3_s3": "Agent review automation (Day 3 · S3)",
    "lab_d3_s4": "Secret scanning & CI quality gate (Day 3 · S4)",
}


def lab_markers_of(keywords: Iterable[str]) -> list[str]:
    """Return the lab markers present in a test's keywords."""
    names = set(keywords)
    return [marker for marker in LAB_MARKERS if marker in names]
