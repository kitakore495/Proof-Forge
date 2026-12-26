"""Run from the repository root with python -m experiments.contract_forms."""
import z3

from proof_forge.frontend import parse
from proof_forge.symbolic import formula
from proof_forge.synthesis import infer


def compare(k):
    fn = parse(f"""def batches(n):
    count = 0
    while n > 0:
        if n >= {k}:
            n -= {k}
        else:
            n = 0
        count += 1
    return count
""")
    goals = {
        "quotient": f"result == (old_n + {k-1}) // {k}",
        "bounds": f"{k} * result >= old_n and {k} * (result - 1) < old_n",
    }
    env = {key: z3.Int(key) for key in ("old_n", "result")}
    solver = z3.Solver()
    solver.set(timeout=5000)
    solver.add(env["old_n"] >= 0,
               z3.Xor(*(formula(goals, key, env) for key in goals)))
    if solver.check() != z3.unsat:
        raise RuntimeError("Could not establish equivalent contract forms")
    for form, goal in goals.items():
        spec = f'[contract]\nrequires = "old_n >= 0"\nensures = "{goal}"'
        for mode in ("base", "lift", "recover"):
            result, log = infer(fn, spec, lift=mode == "lift", recover_div=mode == "recover")
            yield k, form, mode, result.report.verdict, result.report.termination, log[-1].split("：")[-1]


if __name__ == "__main__":
    print("capacity form mode proof termination screening_calls")
    for capacity in (2, 3, 5, 7, 11):
        for row in compare(capacity):
            print(*row)
