"""Select one checked local violation for the next invariant proposal."""
from dataclasses import replace

import z3
from z3.z3util import get_vars

from .core import verify
from .feedback import at, describe


GUIDANCE = {
    "init": "Allow the shown initial state. Check constants and initial bounds.",
    "preserve": "Include the successor or exclude the predecessor inductively. "
                "Look for a relation preserved across branches.",
    "exit": "Exclude this incorrect exit. Consider bounds, differences or residues "
            "of state variables while retaining all reachable states.",
    "lower_bound": "Establish a lower bound on the fixed rank at active heads.",
    "decrease": "Exclude nondecreasing active transitions if unreachable.",
}


def diagnose(loop, saved=None, timeout_ms=1000):
    """Replay by validating the saved assignment, not solver model equality."""
    report = verify(loop, timeout_ms)
    for name, advice in GUIDANCE.items():
        check = report.checks.get(name)
        if not check or check.status != "sat":
            continue
        values = saved["values"] if saved is not None else check.assignment
        violation = z3.Not(loop.obligations()[name])
        if (not isinstance(values, dict) or set(values) != {str(v) for v in get_vars(violation)}
                or any(type(v) is not int for v in values.values())
                or not z3.is_true(at(violation, values))):
            raise ValueError("invalid local witness")
        selected = replace(report, checks={name: replace(check, assignment=values)})
        event = describe(loop, selected)[0]
        event.pop("reused_from")
        event["advice"] = advice
        result = dict(values=values, event=event)
        if saved is not None and saved != result:
            raise ValueError("diagnostic drift")
        return result
    if saved is not None:
        raise ValueError("no matching violation")
    return None
