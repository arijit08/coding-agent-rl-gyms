import hashlib
import heapq
import json


def fingerprint(name, revision, dependencies):
    encoded = json.dumps([name, revision, dependencies], separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def plan(nodes, targets, cache):
    pending = list(targets)
    prerequisites = {}
    missing = set()
    while pending:
        name = pending.pop()
        if name in prerequisites or name in missing:
            continue
        if name not in nodes:
            missing.add(name)
            continue
        dependencies = sorted(set(nodes[name]["deps"]))
        prerequisites[name] = dependencies
        pending.extend(dependencies)
    if missing:
        raise ValueError("unknown node: " + min(missing))

    consumers = {name: [] for name in prerequisites}
    remaining = {}
    for name, dependencies in prerequisites.items():
        remaining[name] = len(dependencies)
        for dep in dependencies:
            consumers[dep].append(name)

    ready = [name for name, count in remaining.items() if count == 0]
    heapq.heapify(ready)
    order = []
    rebuild = []
    next_cache = dict(cache)
    while ready:
        name = heapq.heappop(ready)
        order.append(name)
        pairs = [[dep, next_cache[dep]] for dep in prerequisites[name]]
        key = fingerprint(name, nodes[name]["revision"], pairs)
        if cache.get(name) != key:
            rebuild.append(name)
        next_cache[name] = key
        for child in consumers[name]:
            remaining[child] -= 1
            if remaining[child] == 0:
                heapq.heappush(ready, child)

    if len(order) != len(prerequisites):
        raise ValueError("dependency cycle")
    return {"order": order, "rebuild": rebuild, "cache": next_cache}
