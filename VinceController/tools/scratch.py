"""VinceController's scratch dir: .run/<phase>/controller (2.7 T2, R2.7-004).

phase() = aio/build.py _phase(): env VV_PHASE, else word 3 of phase-ends/current/PHASE_PLAN.md line 1, else "build"
(the public source tree has no plan). The tools run with -I, so they load this file by path (importlib).
"""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def phase():
    # "# Phase 1.4 — ..." -> "1.4"; scratch lives under .run/<phase>/ only
    if os.environ.get("VV_PHASE"):
        return os.environ["VV_PHASE"]
    plan = REPO / "phase-ends" / "current" / "PHASE_PLAN.md"
    if not plan.exists():  # the public source tree (release.py public) has no plan: scratch under .run/build/
        return "build"
    head = plan.read_text(encoding="utf-8").split("\n", 1)[0].split()
    assert len(head) >= 3 and head[1] == "Phase", "PHASE_PLAN.md header"
    return head[2]


SCRATCH = REPO / ".run" / phase() / "controller"
