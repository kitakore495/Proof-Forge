"""Post-hoc experiment on existing data. Does not change the default engine."""
import ast
from itertools import combinations, islice
import json

from experiments.patch_review import trial
from experiments.screen_review import programs
from experiments.v4_cases import fresh
from experiments.v4_review import samples
from proof_forge.composition import compose, replay_minimum
from proof_forge.frontend import parse
from proof_forge.pipeline import analyze
from proof_forge.synthesis import attempt
from proof_forge.vocabulary import clauses, vocabulary


def tightness(proposals):
    """Hypothesize that one of two same-direction bounds is attained."""
    groups = {}
    for _, text in proposals:
        for clause in clauses(text):
            node = ast.parse(clause, mode="eval").body
            if (not isinstance(node, ast.Compare) or len(node.ops) != 1
                    or not isinstance(node.ops[0], (ast.LtE, ast.GtE))
                    or not isinstance(node.left, ast.Name)):
                continue
            key = (node.left.id, type(node.ops[0]))
            groups.setdefault(key, {})[ast.unparse(node.comparators[0])] = None
    for (lhs, _), targets in groups.items():
        for a, b in combinations(targets, 2):
            yield "tightness", f"{lhs} == ({a}) or {lhs} == ({b})"


def compare(task, seed, proposals):
    fn = parse(task.source)
    original = attempt(fn, task.spec, seed["invariant"], seed["rank"], 1000)
    derived = list(islice(tightness(proposals), 16))
    row = dict(case=task.key, proposed=len(derived))
    for label, facts in [("original", proposals), ("derived", derived),
                         ("together", proposals + derived)]:
        pool = vocabulary(fn, original, facts)
        result, trace = compose(fn, task.spec, original, pool, lambda: 1000)
        if result and replay_minimum(fn, task.spec, trace, 1000).report.verdict != "PROVED":
            raise RuntimeError("cannot reproduce")
        row[label] = dict(status=trace["outcome"],
                          chosen=[pool[i] for i in trace.get("chosen", [])])
    return row


if __name__ == "__main__":
    for _, task, index, archive in programs():
        if archive["eligible"]:
            row = trial(task, index, archive=archive)
            proposals = [(m, row["arms"][m]["normalized"]) for m in ("replace", "append")
                         if "normalized" in row["arms"][m]]
            print(json.dumps(compare(task, row["seed"], proposals)), flush=True)
    for task in fresh():
        if task.key in samples():
            baseline = analyze(task.source, task.spec, bound=8)
            proposal = samples()[task.key]["proposal"]
            print(json.dumps(compare(task, baseline["selected"],
                                     [("model", proposal["invariant"])])), flush=True)
