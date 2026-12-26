"""Fixed development pairs. No claims of unseen data or AI performance."""
from pathlib import Path
import json

from proof_forge.frontend import parse
from proof_forge.crosscheck import compare

ROOT = Path(__file__).resolve().parents[1] / "examples"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def pair(pre, a, b, invariant, rank):
    def spec(goal):
        return (f'[contract]\nrequires = "{pre}"\nensures = "{goal}"\n'
                f'[proof]\ninvariant = "{invariant}"\nrank = "{rank}"\n')
    return spec(a), spec(b)


def cases():
    # The original division example is a control, not a new family.
    reference = read("batches.toml")
    proof = reference[reference.index("[proof]"):]
    yield ("batches", read("batches.py"), reference, read("batches_bounds.toml") + "\n" + proof)
    yield ("transfer", read("transfer.py"), read("transfer.toml"), read("transfer_balance.toml"))
    yield ("interval", """def shrink(lo, hi):
    while hi > lo:
        hi -= 1
    return hi
""", *pair("old_lo <= old_hi", "result == old_lo",
           "result >= old_lo and result <= old_lo",
           "lo == old_lo and hi >= lo", "hi - lo"))
    yield ("pairing", """def pairing(x, y):
    pairs = 0
    while x > 0 and y > 0:
        x -= 1
        y -= 1
        pairs += 1
    return pairs
""", *pair("old_x >= 0 and old_y >= 0",
           "(old_x <= old_y and result == old_x) or (old_y < old_x and result == old_y)",
           "result <= old_x and result <= old_y and (result == old_x or result == old_y)",
           "x >= 0 and y >= 0 and x + pairs == old_x and y + pairs == old_y", "x"))
    yield ("stride", """def advance(k):
    i = 0
    distance = 0
    while i < k:
        distance += 4
        i += 1
    return distance
""", *pair("old_k >= 0", "result == 4 * old_k",
           "result - old_k == 3 * old_k",
           "k == old_k and i >= 0 and i <= k and distance == 4 * i", "k - i"))


def rows():
    for name, source, a, b in cases():
        fn = parse(source)
        for mode in ("base", "lift", "recover", "supplied"):
            data = compare(fn, a, b, mode=mode)
            if data["status"] == "CONFLICT" or not data["matrix"]:
                raise RuntimeError((name, mode, data["status"]))
            yield {"case": name, **data}


if __name__ == "__main__":
    for row in rows():
        print(json.dumps(row))
