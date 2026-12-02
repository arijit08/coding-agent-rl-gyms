import hashlib
import json


def fingerprint(name, revision, dependencies):
    encoded = json.dumps([name, revision, dependencies], separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def plan(nodes, targets, cache):
    selected = set(targets)
    for name in targets:
        selected.update(nodes[name]["deps"])

    order = sorted(selected)
    rebuild = []
    for name in order:
        key = fingerprint(name, nodes[name]["revision"], [])
        if cache.get(name) != key:
            rebuild.append(name)
        cache[name] = key
    return {"order": order, "rebuild": rebuild, "cache": cache}
