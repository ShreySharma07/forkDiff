import shutil
from pathlib import Path

import pytest

from forkdiff.task import TaskError, load_task

EXAMPLE = Path(__file__).parent.parent / "examples/tasks/sum-numbers"


@pytest.fixture
def folder(tmp_path):
    return Path(shutil.copytree(EXAMPLE, tmp_path / "task"))


def test_loads_example():
    task = load_task(EXAMPLE)
    assert (task.name, task.network, task.solution_timeout) == ("forkdiff/sum-numbers", True, 60)


@pytest.mark.parametrize(
    "toml, message",
    [
        ("[[steps]]\nname = 'one'", "multi-step"),
        ("[environment]\nos = 'Windows'", "non-Linux"),
        ("[environment]\nnetwork_mode = 'allowlist'\nallowed_hosts = ['pypi.org']", "allowlist"),
        ("[agent]\nnetwork_mode = 'no-network'", "different network_mode"),
        ("[verifier]\nenvironment_mode = 'separate'", "separate verifier"),
        ("[environment.healthcheck]\ncommand = 'true'", "healthcheck"),
        ("[verifier.env]\nKEY = '${SECRET}'", "host variable"),
        ("not toml", "cannot parse"),
    ],
)
def test_refuses_what_it_cannot_reproduce(folder, toml, message):
    (folder / "task.toml").write_text(toml)
    with pytest.raises(TaskError, match=message):
        load_task(folder)


@pytest.mark.parametrize("missing", ["task.toml", "solution/solve.sh", "tests/test.sh"])
def test_refuses_incomplete_folder(folder, missing):
    (folder / missing).unlink()
    with pytest.raises(TaskError, match=Path(missing).name):
        load_task(folder)


@pytest.mark.parametrize("line", ["network_mode = 'no-network'", "allow_internet = false"])
def test_no_network(folder, line):
    (folder / "task.toml").write_text(f"[environment]\n{line}")
    assert load_task(folder).network is False
