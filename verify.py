"""Run Harbor controls and fail on missing trials, harness errors or wrong rewards."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parent
TASKS = ROOT / "tasks"


def check_fixtures():
    for task in TASKS.iterdir():
        config = tomllib.loads((task / "task.toml").read_text())
        app = task / "environment" / "app"
        fixtures = task / "tests" / "fixtures"
        for file in app.rglob("*"):
            relative = file.relative_to(app)
            if not file.is_file() or "__pycache__" in relative.parts:
                continue
            if "/app/" + relative.as_posix() in config["artifacts"]:
                continue
            if file.read_bytes() != (fixtures / relative).read_bytes():
                raise ValueError(f"Grading fixture differs from starter: {file}")


def check_results(job, expected, agent, reward):
    seen = set()
    for path in sorted(job.glob("*/result.json")):
        trial = json.loads(path.read_text(encoding="utf-8"))
        name = trial["task_name"]
        if name in seen or trial["exception_info"] or trial["config"]["agent"]["name"] != agent:
            raise RuntimeError(f"Invalid trial: {path}")
        seen.add(name)
        actual = trial["verifier_result"]["rewards"]["reward"]
        verifier = path.parent / "verifier"
        log = (verifier / "test-stdout.txt").read_text(encoding="utf-8")
        if actual != reward or float((verifier / "reward.txt").read_text()) != reward:
            raise RuntimeError(f"Expected {reward}, got {actual}: {path}")
        # A zero due to a missing runner or failed test collection is inconclusive.
        if reward == 0 and "FAILED" not in log:
            raise RuntimeError(f"Missing failed-test evidence: {path}")
        print(f"{name:30} {agent:8} {actual:.0f}")
    if seen != expected:
        raise RuntimeError(f"Trial set mismatch: expected {expected}, got {seen}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harbor", default=shutil.which("harbor"))
    args = parser.parse_args()
    if not args.harbor:
        parser.error("Install Harbor or pass --harbor with the executable path.")
    check_fixtures()
    jobs = ROOT / "jobs"
    jobs.mkdir(exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="controls-", dir=jobs))
    expected = {p.parent.name for p in TASKS.glob("*/task.toml")}
    if len(expected) != 3:
        raise RuntimeError("Expected three tasks")
    env = dict(os.environ, HARBOR_TELEMETRY="0", PYTHONUTF8="1")
    for agent, reward in [("oracle", 1), ("nop", 0)]:
        subprocess.run(
            [args.harbor, "run", "-p", str(TASKS), "-a", agent, "-n", "1",
             "--jobs-dir", str(run), "--job-name", agent],
            cwd=ROOT, env=env, check=True,
        )
        check_results(run / agent, expected, agent, reward)
    print(f"All six controls passed. Logs in {run}")


if __name__ == "__main__":
    main()
