# Coding agent RL gyms

Three executable coding challenges by me (Arijit). Each starts with a reproducible bug in a Python project and scores the agent's repair in a fresh Docker container. The tasks use the Harbor format used by Terminal-Bench 2.0. They are independent portfolio projects.

## Explore the tasks

| Task brief | What the agent repairs | What the grader checks |
| --- | --- | --- |
| [Incremental build planner](tasks/incremental-build-planner/instruction.md) | A build system misses transitive changes and schedules targets before their dependencies. | Deterministic scheduling, content-based invalidation, invalid graphs, input preservation, CLI recovery and a 5,000-node shared graph. |
| [Furniture quote engine](tasks/furniture-quote-engine/instruction.md) | A pricing pipeline guesses material rates and miscalculates mixed-unit orders. | All 20 sample orders, shuffled inputs, strict aliases, discount thresholds and exact half-cent rounding. |
| [Webhook payment ledger](tasks/webhook-ledger-idempotency/instruction.md) | Duplicate or out-of-order deliveries corrupt balances and transaction state. | All four SQLite tables, event ordering, replay, invalid payloads, rollback after a database write and retry after malformed JSON. |

## Featured task · Incremental build planner

Both the API and UI depend on a shared schema. Changing the schema should rebuild the two consumers and the application. Changing the UI alone should leave the API and schema cached.

```mermaid
flowchart LR
    schema --> api
    schema --> ui
    api --> app
    ui --> app
```

The agent repairs one library module behind an existing CLI. The verifier compares its output against explicit examples and 24 reproducible generated graphs. It runs submitted code in an unprivileged child process and computes expected results separately.

[Starter code](tasks/incremental-build-planner/environment/app/buildplan/planner.py) · [Grading tests](tasks/incremental-build-planner/tests/test_planner.py) · [Reference solution](tasks/incremental-build-planner/solution/planner.py)

## Reproduce the scores

Use Python 3.12 in an activated virtual environment and a running Docker engine with Linux containers and Compose v2. The first build needs internet access to fetch container images and packages. The two built-in agents require no model credentials.

```sh
git clone https://github.com/arijit08/coding-agent-rl-gyms.git
cd coding-agent-rl-gyms
python -m pip install harbor==0.23.0
python verify.py
```

The runner checks that grading fixtures match the original inputs. It runs all three tasks with Harbor's reference agent (`oracle`) and untouched baseline (`nop`), one trial at a time. It checks trial results, reward files and baseline failure logs, and exits unsuccessfully on missing or incorrect results. Detailed logs are saved under `jobs/`.

To try only the software-engineering task, run either command from the repository root.

```sh
harbor run -p tasks/incremental-build-planner -a oracle
harbor run -p tasks/incremental-build-planner -a nop
```

## Validation

| Harbor task | Reference reward | Untouched reward |
| --- | ---: | ---: |
| Incremental build planner | 1 | 0 |
| Furniture quote engine | 1 | 0 |
| Webhook payment ledger | 1 | 0 |

Four additional build-planner trials tested incorrect repairs that dropped dependency fingerprints, used a FIFO ready queue, mutated the input cache, or ignored cycles. Each scored 0. [Recorded results and task checksums](validation.json)

## How grading works

Each task includes its instruction, resource limits, starter image, reference solution and verifier image. Harbor transfers only the declared Python source file into a fresh verifier with its own fixtures and no network access. The reference solution and grading tests stay outside the agent image. The verifier writes a binary reward to `/logs/verifier/reward.txt`.

These runs validate solvability and specific failure cases. Difficulty labels are estimates. Model success rates have not been measured.

[Harbor task format](https://docs.harborframework.com/tasks/overview) · [Separate verification](https://docs.harborframework.com/tasks/separate-verifier)
