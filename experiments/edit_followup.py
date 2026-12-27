"""Post-hoc human suggestions, kept outside the frozen model experiment."""
import json
from experiments.adaptive_review import ROOT, read, score
from experiments.budget_cases import cases

FACTS = {
    "exchange": "n >= 2",
    "stripe": "s == n % 3 - old_n % 3",
    "gate": ("(n > k and count == old_n - n) or "
             "(n <= k and old_n > k and count == old_n - k) or "
             "(old_n <= k and count == 0)"),
}


if __name__ == "__main__":
    for task, row in zip(cases(), read(ROOT / "local_edit_samples.jsonl"), strict=True):
        if task.number in FACTS:
            assert task.key == row["key"]
            fact = FACTS[task.number]
            print(json.dumps(dict(key=task.key, fact=fact,
                                  **score(task, row["seed"], {"condition": fact}))))
