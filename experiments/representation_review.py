"""Fixed development controls. Run with the v3.19 or current verifier."""
import json

from experiments.refinement_review import HALF, controls, frequency


def variants():
    base = next(s for _, name, s, _, _ in controls() if name == "cached_first")
    for policy, source in [
        ("first", base),
        ("recent", base.replace("if seen == 0:", "if seen % 2 == 0:")),
    ]:
        for scale, offset in [(1, 0), (1, 1), (-1, 9), (3, -7), (-5, 13)]:
            decoded = f"(saved - ({offset})) // {abs(scale)}"
            if scale < 0:
                decoded = f"-({decoded})"
            yield f"{policy}_{scale}_{offset}", source.replace(
                "saved = x", f"saved = {scale} * x + ({offset})").replace(
                "candidate = saved", f"candidate = {decoded}"), True
    yield "unused", base.replace("seen = 0", "noise = 0\n    seen = 0").replace(
        "seen += 1", "noise = 7 * x + 5\n        seen += 1"), True
    yield "wrong_offset", base.replace("saved = x", "saved = x + 8").replace(
        "candidate = saved", "candidate = saved - 7"), False
    yield "wrong_divisor", base.replace("saved = x", "saved = 3 * x").replace(
        "candidate = saved", "candidate = saved // 2"), False
    yield "sample_trap", base.replace("saved = x", """saved = x
            if x > 1:
                saved = x + 1"""), False


if __name__ == "__main__":
    for case, src, correct in variants():
        print(json.dumps(dict(case=case, correct=correct, **frequency(src, HALF.spec(), 4)),
                         ensure_ascii=False), flush=True)
