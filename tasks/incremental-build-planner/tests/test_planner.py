import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest


# Load the submission in a child process. Expected values stay in the parent.
DRIVER = """
import copy, json, sys
from buildplan import plan

results = []
for args in json.load(sys.stdin):
    original = copy.deepcopy(args)
    try:
        result = plan(*args)
    except ValueError as exc:
        result = {"error": str(exc)}
    else:
        assert result["cache"] is not args[2], "cache must be a fresh object"
    assert args == original, "inputs changed"
    results.append(result)
json.dump(results, sys.stdout)
"""


def run(*args, **kwargs):
    return subprocess.run(
        [sys.executable, "-B", *args], cwd="/app", text=True, capture_output=True,
        timeout=30, user=65534, group=65534, extra_groups=[], **kwargs
    )


def node(*deps, rev="v1"):
    return {"revision": rev, "deps": list(deps)}


def expected(nodes, order, cache):
    # Orders come from explicit examples or the small-graph scan below.
    keys = dict(cache)
    for name in order:
        deps = sorted(set(nodes[name]["deps"]))
        payload = [name, nodes[name]["revision"], [[dep, keys[dep]] for dep in deps]]
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        keys[name] = hashlib.sha256(encoded).hexdigest()
    return {
        "order": order,
        "rebuild": [name for name in order if keys[name] != cache.get(name)],
        "cache": keys,
    }


class PlannerTests(unittest.TestCase):
    def check_calls(self, cases):
        args = [case[:3] for case in cases]
        proc = run("-c", DRIVER, input=json.dumps(args))
        self.assertEqual(proc.returncode, 0, proc.stderr[-1200:])
        results = json.loads(proc.stdout)
        self.assertEqual(len(results), len(cases))
        for index, (result, case) in enumerate(zip(results, cases)):
            with self.subTest(case=index):
                if len(case[0]) > 100:
                    self.assertTrue(result == case[3], "Deep graph plan mismatch")
                else:
                    self.assertEqual(result, case[3])

    def test_incremental_diamond(self):
        nodes = {
            "z": node(), "app": node("b", "a", "a"),
            "a": node("seed"), "b": node("seed"), "seed": node(),
            "unused": node("missing"),
        }
        targets = ["z", "app", "app"]
        order = ["seed", "a", "b", "app", "z"]
        cold = {"retired": "keep", "unused": "keep too"}
        warm = expected(nodes, order, cold)["cache"]
        partial = {k: v for k, v in warm.items() if k != "seed"}
        cases = []
        for graph, cache in [
            (nodes, cold), (nodes, warm), (nodes, partial),
            (dict(nodes, seed=node(rev="v2")), warm),
            (dict(nodes, b=node("seed", rev="v2")), warm),
            (dict(nodes, app=node("a", "b")), warm),
            (dict(nodes, app=node("a", "b", "seed")), warm),
        ]:
            cases.append((graph, targets, cache, expected(graph, order, cache)))
        self.check_calls(cases)

    def test_reachable_errors_and_recovery(self):
        graph = {"loop": node("loop"), "x": node("y"), "y": node("x"),
                 "ok": node(), "broken": node("absent", "zz")}
        cache = {"ok": "stale"}
        cases = []
        for targets, error in [
            (["loop"], "dependency cycle"), (["ok", "x"], "dependency cycle"),
            (["unknown"], "unknown node: unknown"),
            (["x", "broken", "zzz"], "unknown node: absent"),
            (["broken", "AAA"], "unknown node: AAA"),
        ]:
            cases.append((graph, targets, cache, {"error": error}))
        for targets in ([], ["ok"]):
            cases.append((graph, targets, cache, expected(graph, targets, cache)))
        self.check_calls(cases)

    def test_generated_graphs(self):
        rng = random.Random(417)
        cases = []
        for _ in range(24):
            names = ["a", "A", "aa", "lib/é", "lib:a", "m", "n", "z", "q", "x"]
            rng.shuffle(names)
            nodes = {}
            for index, name in enumerate(names):
                deps = [dep for dep in names[:index] if rng.random() < 0.35]
                nodes[name] = node(*deps, rev="π-" + str(rng.randrange(999)))
            # Independent readiness scan for these small, fully targeted graphs.
            todo = set(names)
            order = []
            while todo:
                ready = min(n for n in todo if todo.isdisjoint(nodes[n]["deps"]))
                todo.remove(ready)
                order.append(ready)
            cache = expected(nodes, order, {})["cache"]
            nodes[rng.choice(names)]["revision"] += "!"
            rng.shuffle(names)
            cases.append((nodes, names, cache, expected(nodes, order, cache)))
        self.check_calls(cases)

    def test_deep_shared_graph(self):
        order = [str(i) for i in range(5000)]
        graph = {name: node(*order[max(0, i - 2):i]) for i, name in enumerate(order)}
        self.check_calls([(graph, [order[-1]], {}, expected(graph, order, {}))])

    def test_cli_and_preserved_output(self):
        with tempfile.TemporaryDirectory() as folder:
            os.chown(folder, 65534, 65534)
            output = Path(folder) / "plan.json"
            args = ("-m", "buildplan", "manifest.json", "cache.json", str(output))
            first = run(*args, "app")
            self.assertEqual(first.returncode, 0, first.stderr)
            original = output.read_bytes()
            nodes = json.loads(Path("/app/manifest.json").read_text())
            self.assertEqual(json.loads(original),
                             expected(nodes, ["schema", "api", "ui", "app"], {}))
            failure = run(*args, "absent")
            self.assertEqual(failure.returncode, 2)
            self.assertEqual(failure.stderr.strip(), "unknown node: absent")
            self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
