"""Post-hoc decoder experiment. Monkey-patch proposal generation only."""
import ast
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from experiments.envelope_review import cases
from proof_forge import relations
from proof_forge.recheck import identity
from proof_forge.sequence import analyze_scan


def expressions(nodes, variables):
    for node in nodes:
        used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        if (len(used) == 1 and used <= set(variables)
                and isinstance(node, ast.BinOp)):
            yield "(" + ast.unparse(node) + ")"


def proposal_atoms(rules):
    for rule in rules:
        tree = ast.parse(rule, mode="eval").body
        if isinstance(tree, ast.Compare) and len(tree.ops) == 1 and isinstance(tree.ops[0], ast.Eq):
            yield tree.left
            yield tree.comparators[0]


def run():
    _, target, source, change = list(cases())[-1]
    spec = f'[sequence]\ngoal="{target}"'
    record = json.loads(Path(__file__).with_name("envelope_answer.json").read_text())
    if record["identity"] != identity(source, spec):
        raise ValueError("case drift")

    def archived(msg, key, **kwargs):
        if hashlib.sha256(msg.encode()).hexdigest() != record["prompt_hash"]:
            raise AssertionError("prompt drift")
        return dict(content=json.dumps(record["answer"]))

    with patch("proof_forge.provider.request", archived), \
            patch("proof_forge.provider.configured_key", return_value="offline"):
        original = analyze_scan(source, spec, 5, deepseek=True)
    if original.get("proposal_error") or original["api_calls"] != 1:
        raise ValueError("archive mismatch")
    print("original", original["status"], original["steps"][-1]["checks"])
    generate = relations.envelopes
    result = ast.parse(source).body[0].body[-1].value
    for label, nodes in [("answer", list(proposal_atoms(record["answer"]["relations"]))),
                         ("source", list(ast.walk(result)))]:
        def candidates(variables, aliases):
            atoms = list(dict.fromkeys(expressions(nodes, variables)))
            print(label, atoms)
            yield from generate(atoms, aliases)
        with patch.object(relations, "envelopes", candidates):
            r = analyze_scan(source, spec, 0)
        if r["status"] == "PROVED":
            if analyze_scan(source, r["proof"], 0).get("method") != "supplied":
                raise ValueError("failed proof replay")
            if analyze_scan(source.replace(*change), r["proof"], 5)["status"] != "DISPROVED":
                raise ValueError("failed negative control")
        print(label, r["status"], r.get("relations"))


if __name__ == "__main__":
    run()
