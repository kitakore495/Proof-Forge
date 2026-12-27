"""Post-hoc symbolic comparison. Mutate only the previous proposal."""
import ast
import json

from experiments.adaptive_review import failures, score


def neighbors(text):
    tree = ast.parse(text, mode="eval")
    seen = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            old = node.value
            for delta in (-1, 1):
                node.value = old + delta
                candidate = ast.unparse(tree)
                node.value = old
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate


def review(task, row, mode):
    previous = row["answers"][mode]["condition"]
    counts = {}
    first = None
    for text in neighbors(previous):
        result = score(task, row["seed"], {"condition": text})
        status = result["status"]
        counts[status] = counts.get(status, 0) + 1
        if first is None and status == "PROVED":
            first = text
    return dict(case=task.key, mode=mode, counts=counts, first=first)


if __name__ == "__main__":
    for job in failures():
        print(json.dumps(review(*job)))
