# Repair the incremental build planner

A shared dependency can change without the application being scheduled for rebuild. The current planner also schedules consumers before their prerequisites. Repair `/app/buildplan/planner.py`. This is the only submitted file. Use the Python standard library. The package exports `from buildplan import plan` and includes a working command-line wrapper.

## Contract

`plan(nodes, targets, cache)` takes three JSON-compatible inputs. All node names are nonempty, case-sensitive strings. Each node maps to an object containing a string `revision` and a list `deps` of node names. Targets are a list of names. The cache maps names to previously built fingerprint strings.

Return a dictionary with exactly these three keys.

- `order` lists all targets and their transitive prerequisites once each. At every step choose the lexicographically smallest ready name using Python string order. A node is ready when all its prerequisites already appear in the list. Repeated targets and dependency names count once.
- `rebuild` is the subsequence of `order` whose new fingerprints differ from the input cache or are absent from it. A missing prerequisite cache entry alone does not invalidate a consumer whose own fingerprint still matches.
- `cache` is a fresh dictionary containing the input entries with fingerprints updated for every node in `order`. Keep unrelated entries, including names absent from the manifest. Planning assumes the scheduled builds succeed.

For each node use the supplied `fingerprint(name, revision, dependencies)` convention. The last argument is a list of `[dependency_name, new_dependency_fingerprint]` pairs sorted by unique dependency name. Hash the UTF-8 encoding of `json.dumps([name, revision, dependencies], ensure_ascii=True, separators=(",", ":"))` using SHA-256 and return lowercase hex. A leaf uses an empty list.

## Errors and scope

Inspect only the graph reachable from the requested targets. If any reachable name is missing, raise `ValueError("unknown node: " + name)` with the lexicographically smallest missing name. This error takes precedence over reachable cycles. Otherwise a reachable cycle, including a self-loop, raises `ValueError("dependency cycle")`. An empty target list produces empty lists and a copy of the original cache.

Preserve all inputs on success and failure. Calls are independent. Support chains up to 5,000 nodes and shared subgraphs without repeatedly traversing all paths.

## Try it

From `/app`, run `python -m buildplan manifest.json cache.json plan.json app`. The sample order is `["schema", "api", "ui", "app"]`. A cold cache schedules all four. Reusing the returned cache schedules none. The wrapper exits with code 2 on graph errors, prints the message to stderr and preserves any existing output.
