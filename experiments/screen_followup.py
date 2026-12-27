"""Post-hoc ablation on the first fresh case, outside the main study."""
import json

from experiments.adaptive_review import ROOT, read
from experiments.patch_review import fingerprint
from experiments.screen_cases import cases
from proof_forge.feedback import describe
from proof_forge.frontend import parse
from proof_forge.synthesis import attempt


def results():
    task = next(cases())
    row = read(ROOT / "screen_samples.jsonl")[0]
    if task.key != "batches/primary" or row["fingerprint"] != fingerprint(task):
        raise ValueError("case drift")
    seed = row["seed"]
    lower = "n >= 2"
    stride = "delivered % 4 == 0"
    for extras in ([], [lower], [stride], [lower, stride]):
        text = " and ".join([seed["invariant"], *extras])
        a = attempt(parse(task.source), task.spec, text, seed["rank"], 1000)
        yield dict(extra=extras, status=a.report.verdict,
                   checks={k: c.status for k, c in a.report.checks.items()},
                   evidence=describe(a.model, a.report))


if __name__ == "__main__":
    for r in results():
        print(json.dumps(r))
