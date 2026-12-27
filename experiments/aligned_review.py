"""Secondary analysis: match useful input counts as well as proposal caps."""
import json

from experiments.equal_review import fresh, history, natural
from experiments.hidden_review import jobs, verify


def aligned(row, src, spec):
    roles = ("symbolic", "model")
    atoms = {arm: row[arm]["search"]["atoms"] for arm in roles}
    size = min(map(len, atoms.values()))
    if size == 0:
        raise ValueError("no comparable expressions")
    out = dict(key=row["key"], limit=size)
    for arm in roles:
        inputs = atoms[arm][:size]
        out[arm] = dict(inputs=inputs, **verify(src, spec, {"features": inputs}))
    counts = {out[arm]["search"]["tested"] for arm in roles}
    if len(counts) != 1:
        raise ValueError("relation counts differ")
    return out


if __name__ == "__main__":
    cases = {name: (src, target) for name, arm, _, src, target, *_ in jobs()
             if arm == "features"}
    cases.update({key: (src, target) for key, _, src, target in natural()})
    for suite in (history(), fresh("replay")):
        for row in suite:
            if "symbolic" in row:
                print(json.dumps(aligned(row, *cases[row["key"]])), flush=True)
