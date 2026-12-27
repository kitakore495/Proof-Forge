"""One contract, several proposal sources, independent checks and concrete replay."""
import ast
from dataclasses import asdict
import json
from time import monotonic
import tomllib


from . import __version__, provider
from .core import verify
from .composition import compose, observations
from .vocabulary import vocabulary
from .boundaries import probe
from .counterexample import diagnose
from .feedback import describe
from .frontend import parse
from .ir import While
from .repair import repair as fix_rank
from .strengthen import eligible, extend, initial, template_repair
from .stride import repair as fix_stride
from .symbolic import build
from .synthesis import Attempt, attempt, contract_only, infer

REPLAY_ERRORS = {"MODEL_MISMATCH", "OUTSIDE_DOMAIN", "REPLAY_ERROR"}
MODES = ("affine", "recover_div", "balance", "base", "lift")


class Expired(Exception):
    pass


def score(trial):
    r = trial.report
    return (r.verdict == "PROVED", r.domain.status == "sat", r.partial, r.termination,
            sum(c.status == "unsat" for c in r.checks.values()))


def analyze(source, spec, *, bound=None, budget_ms=15000, candidates=None, deepseek=False,
            progress=None, classic=False):
    adaptive = bound is None
    if adaptive:
        bound = 32
    if not 0 <= bound <= 1000 or not 1 <= budget_ms <= 3600000:
        raise ValueError("预算或搜索范围无效")
    if candidates is not None and deepseek:
        raise ValueError("只能选一种外部候选来源")
    start = monotonic()
    fn = parse(source)
    contract = contract_only(spec)
    loop = any(isinstance(s, While) for s in fn.body)
    supplied = "proof" in tomllib.loads(spec)
    if supplied and not loop:
        raise ValueError("无循环的函数只需要 [contract]")
    proposals = json.loads(candidates) if candidates is not None else []
    if candidates is not None and (not isinstance(proposals, list) or not 1 <= len(proposals) <= 32):
        raise ValueError("候选文件必须是含 1 至 32 项的 JSON 数组")
    data = dict(version=__version__, function=fn.name, parameters=fn.params,
                contract=tomllib.loads(contract)["contract"], bound=bound, adaptive=adaptive, budget_ms=budget_ms,
                status="UNKNOWN", steps=[], selected=None, evidence=None, api_calls=0)
    best = None
    seen = set()

    def remaining():
        ms = budget_ms - int(1000 * (monotonic() - start))
        if ms <= 0:
            raise Expired
        return min(ms, 5000)

    def event(method, status, **more):
        data["steps"].append(dict(method=method, status=status,
                                  at_ms=round(1000 * (monotonic() - start)), **more))
        if progress:
            progress(data)

    def record(method, trial, **more):
        nonlocal best
        r = trial.report
        item = dict(invariant=trial.invariant, rank=trial.rank,
                    domain=r.domain.status, partial=r.partial, termination=r.termination,
                    checks={k: c.status for k, c in r.checks.items()},
                    failures=describe(trial.model, r))
        if best is None or score(trial) > score(best):
            data["selected"] = dict(method=method, **item)
            best = trial
        event(method, r.verdict, **item, **more)
        if r.verdict == "PROVED":
            data.update(status="PROVED", proof=trial.text)
            return True
        if r.domain.status == "unsat":
            data["status"] = "INVALID_SPEC"
            return True
        return False

    def try_hint(method, trial, **more):
        if record(method, trial, **more):
            return True
        key = (trial.invariant, trial.rank)
        if key in seen:
            return False
        seen.add(key)
        if eligible(trial.report):
            clause, fixed = fix_stride(fn, trial.text, remaining())
            if fixed is not None:
                return record(method + "+stride", fixed, clause=clause)
        elif trial.report.partial and any(c.status == "sat" for c in trial.report.checks.values()):
            fixed, info = fix_rank(fn, trial.text, steps=min(8, bound), timeout_ms=remaining())
            if fixed.report.verdict == "PROVED":
                return record(method + "+rank", fixed)
            event(method + "+rank", info["stop"])
        return False

    def search_error():
        if best.report.domain.status != "sat" or best.report.partial:
            return False
        evidence = None
        if adaptive:
            evidence, stats = probe(source, best.text, fn, min(100, remaining()))
            data["boundary"] = stats
            event("boundary", evidence.status if evidence else "NO_HIT", **stats)
        if evidence is None:
            data["search"] = "symbolic"
            evidence = diagnose(source, best.text, fn, best.model, best.report,
                                bound=bound, timeout_ms=min(remaining(), max(1, budget_ms // 4)))
        else:
            data["search"] = "boundary"
        data["evidence"] = asdict(evidence)
        event("replay", evidence.status)
        if evidence.status == "VIOLATION":
            data["status"] = "DISPROVED"
            return True
        if evidence.status in REPLAY_ERRORS:
            data["status"] = "CHECK_ERROR"
            return True
        return False

    tried = set()

    def supplement(method, trial):
        if not eligible(trial.report) or trial.invariant in tried:
            return False
        tried.add(trial.invariant)
        outcome = template_repair(fn, trial.text, remaining())
        if outcome["status"] == "PASS":
            fixed = extend(fn, trial.text, outcome["clause"], remaining())
            return record(method + "+template", fixed, clause=outcome["clause"])
        event(method + "+template", outcome["status"], tried=outcome["tried"])
        return False

    def run():
        if not loop:
            model = build(fn, contract)
            trial = Attempt(None, None, contract, model, verify(model, remaining()))
            if not record("direct", trial):
                search_error()
            return
        if supplied and try_hint("supplied", initial(fn, spec, remaining())):
            return
        for index, mode in enumerate(MODES):
            options = {} if mode == "base" else {mode: True}
            trial, log = infer(fn, contract, remaining(), **options)
            if try_hint(mode, trial, log=log):
                return
            if index == 0 and search_error():
                return
        if data["evidence"] is None and search_error():
            return
        # The composition search fixes the inductive basis and rank.
        seed = best
        composable = not classic and eligible(seed.report)
        external = []

        def combine():
            pool = vocabulary(fn, seed, external)
            solved, trace = compose(fn, contract, seed, pool, remaining)
            data["composition"] = trace
            if solved is not None:
                return record("compose", solved)
            event("compose", trace["outcome"], rounds=trace["rounds"], pool_size=len(pool))
            return False

        if composable and combine():
            return
        if supplement(data["selected"]["method"], best):
            return
        if deepseek:
            try:
                key = provider.configured_key()
            except (OSError, ValueError, LookupError, TypeError, AttributeError):
                event("deepseek", "CONFIG_ERROR")
                return
            if not key:
                event("deepseek", "NO_KEY")
                return
            # Send only the parsed program and contract, not comments or proof hints.
            clean = ast.unparse(ast.parse(source))
            expressions = {k: ast.unparse(ast.parse(v.strip(), mode="eval"))
                           for k, v in data["contract"].items()}
            stripped = "[contract]\n" + "".join(f"{k} = {json.dumps(v)}\n"
                                                for k, v in expressions.items())
            msg = provider.prompt(clean, stripped)
            if composable and not supplied:
                trace = data["composition"]
                msg += ("\nThe following inductive basis and rank are already verified, "
                        "but the exit obligation fails. Local states may be unreachable. "
                        "Return the missing facts as a conjunction in invariant and "
                        "repeat the fixed rank.\n" + json.dumps(dict(
                            basis=seed.invariant, rank=seed.rank,
                            failure=[] if "conflict" in trace else describe(seed.model, seed.report))))
                if "conflict" in trace:
                    msg += ("\nNo subset of these facts can meet these local obligations "
                            "together. Suggest new relations. Include initial states, exclude "
                            "bad exits, and if admitting a transition source admit its target.\n"
                            + json.dumps(dict(facts=[f["text"] for f in trace["pool"]],
                                              obligations=observations(
                                                  seed.model, trace, trace["conflict"]["indices"]))))
            remaining()
            timeout = max(0.1, budget_ms / 1000 - (monotonic() - start) - 0.5)
            data["api_calls"] = 1
            event("deepseek", "REQUESTED")
            try:
                answer = provider.request(msg, key, timeout=timeout)
                data["usage"] = answer.get("usage")
                data["model"] = answer.get("model")
                proposals.append(json.loads(answer["content"]))
            except (OSError, LookupError, ValueError, TypeError, RecursionError) as exc:
                event("deepseek", "PROVIDER_ERROR", reason=type(exc).__name__)
                return
        for i, obj in enumerate(proposals, 1):
            method = "deepseek" if deepseek else f"candidate#{i}"
            if (not isinstance(obj, dict) or set(obj) != {"invariant", "rank"} or
                    any(not isinstance(s, str) or not 0 < len(s.strip()) <= 2048
                        for s in obj.values())):
                event(method, "INVALID")
                continue
            try:
                trial = attempt(fn, contract, obj["invariant"], obj["rank"], remaining())
            except (ValueError, RecursionError):
                event(method, "INVALID")
                continue
            if composable:
                external.append((method, obj["invariant"]))
            if try_hint(method, trial) or supplement(method, trial):
                return
        if external:
            combine()

    try:
        run()
    except Expired:
        data["timeout"] = True
    data["elapsed_ms"] = round(1000 * (monotonic() - start))
    return data
