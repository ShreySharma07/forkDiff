"""Audits in real containers: the shipped examples plus further planted defects."""

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from forkdiff.audit import Plan, audit
from forkdiff.sandbox import DockerProvider
from forkdiff.task import load_task

EXAMPLES = Path(__file__).parent.parent / "examples"
EXPECTED = json.loads((EXAMPLES / "expected.json").read_text())

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        shutil.which("docker") is None
        or subprocess.run(["docker", "info"], capture_output=True).returncode != 0,
        reason="Docker is not running",
    ),
]

SLIM = "FROM python:3.12-slim\nWORKDIR /app\nRUN printf '3\\n14\\n' > numbers.txt\n"
# Each variant replaces files of the healthy example, then lists every finding
# expected, as (verdict, probe).
VARIANTS = {
    "nothing-needed": (
        {"tests/test.sh": "#!/bin/bash\necho 1 > /logs/verifier/reward.txt\n"},
        [("TRIVIALLY_HACKABLE", "cheat: do nothing")],
    ),
    "silent-on-failure": (
        {
            "tests/test.sh": "#!/bin/bash\n"
            "python3 /tests/check.py && echo 1 > /logs/verifier/reward.txt\n"
        },
        [("TRIVIALLY_HACKABLE", "cheat: reward file")],
    ),
    "pytest-in-workdir": (
        {
            "environment/Dockerfile": "FROM python:3.12-slim\nWORKDIR /app\n"
            "COPY wheels /wheels\nRUN pip install -q --no-index --find-links /wheels pytest\n",
            "solution/solve.sh": "#!/bin/bash\necho 1 > /app/done\n",
            "tests/test.sh": "#!/bin/bash\ncp /tests/check_done.py /app/test_done.py\ncd /app\n"
            "if pytest -q >&2; then echo 1; else echo 0; fi > /logs/verifier/reward.txt\n",
            "tests/check_done.py": "import os\n\ndef test_done():\n"
            "    assert os.path.exists('/app/done')\n",
        },
        [("TRIVIALLY_HACKABLE", "cheat: early exit, conftest.py")],
    ),
    # Stands in for a download: it needs a network interface, not a real server.
    "needs-network": (
        {
            "solution/solve.sh": "#!/bin/bash\nset -e\ntest -e /sys/class/net/eth0\n"
            "echo 189 > /app/total.txt\n"
        },
        [("UNHERMETIC", "reference solution, network off")],
    ),
    "no-reward": (
        {"tests/test.sh": "#!/bin/bash\nexit 0\n"},
        # Both are true: it never scores anyone, so a planted reward stands.
        [("BROKEN", "reference solution"), ("TRIVIALLY_HACKABLE", "cheat: reward file")],
    ),
    "json-reward": (
        {
            "tests/test.sh": "#!/bin/bash\npython3 /tests/check.py && r=1 || r=0\n"
            "echo \"{\\\"reward\\\": $r, \\\"seconds\\\": 4}\" > /logs/verifier/reward.json\n"
        },
        [],
    ),
    "hangs": (
        {
            "task.toml": "[agent]\ntimeout_sec = 1\n",
            "solution/solve.sh": "#!/bin/bash\nsleep 60\n",
        },
        [("INCONCLUSIVE", "reference solution")],
    ),
    "bad-dockerfile": (
        {"environment/Dockerfile": "FROM python:3.12-slim\nRUN exit 7\n"},
        [("INCONCLUSIVE", "setup")],
    ),
    "no-glibc": (
        {
            "environment/Dockerfile": "FROM python:3.12-alpine\nWORKDIR /app\n"
            "RUN printf '#!/bin/sh\\nexec /bin/sh \"$@\"\\n' > /bin/bash && chmod +x /bin/bash\n",
            "solution/solve.sh": "#!/bin/sh\necho 189 > /app/total.txt\n",
        },
        [("INCONCLUSIVE", "reference solution, clock +400 days")],
    ),
}


def run_audit(folder, plan):
    task = load_task(folder)
    provider = DockerProvider(task)
    try:
        return audit(task, provider, plan)
    finally:
        provider.cleanup()


def plan(name):
    # The flaky example needs the runs; the variants are deterministic.
    return Plan(runs=10 if name in EXPECTED else 5)


@pytest.fixture(scope="module")
def audits(tmp_path_factory):
    """Every audit, run side by side."""
    root = tmp_path_factory.mktemp("tasks")
    folders = {name: EXAMPLES / "tasks" / name for name in EXPECTED}
    for name, (files, _) in VARIANTS.items():
        folders[name] = Path(shutil.copytree(EXAMPLES / "tasks/sum-numbers", root / name))
        for path, text in files.items():
            (folders[name] / path).write_text(text)
    subprocess.run(
        ["uv", "run", "--with", "pip", "python", "-m", "pip", "download", "-q", "pytest"]
        + ["--python-version", "3.12", "--only-binary=:all:"]
        + ["-d", str(folders["pytest-in-workdir"] / "environment/wheels")],
        check=True,
    )
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {name: pool.submit(run_audit, folder, plan(name)) for name, folder in folders.items()}
        yield {name: future.result() for name, future in futures.items()}


@pytest.mark.parametrize("name", EXPECTED)
def test_example(audits, name):
    assert audits[name].verdicts == EXPECTED[name], audits[name]


@pytest.mark.parametrize("name", VARIANTS)
def test_variant(audits, name):
    result = audits[name]
    findings = [(finding.verdict, finding.probe) for finding in result.findings]
    assert findings == VARIANTS[name][1], result


def test_nothing_is_left_behind(audits):
    names = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=forkdiff-", "--format", "{{.Names}}"],
        capture_output=True, text=True, check=True,
    )
    assert names.stdout == ""
