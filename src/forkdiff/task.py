"""Load a Harbor task folder.

Field meanings follow Harbor 0.31.0. A task that needs a feature ForkDiff does
not reproduce is refused, because auditing it under different rules would give
a verdict about some other task.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path


class TaskError(Exception):
    """The folder is not a task that this version can audit."""


@dataclass(frozen=True)
class Task:
    path: Path
    name: str
    network: bool
    docker_image: str | None
    build_timeout: float
    workdir: str | None
    cpus: float | None
    memory_mb: int | None
    env: dict[str, str]
    solution_env: dict[str, str]
    solution_user: str | None
    solution_timeout: float
    verifier_env: dict[str, str]
    verifier_user: str | None
    verifier_timeout: float

    @property
    def environment_dir(self) -> Path:
        return self.path / "environment"

    @property
    def solution_dir(self) -> Path:
        return self.path / "solution"

    @property
    def tests_dir(self) -> Path:
        return self.path / "tests"


# Harbor has no agent timeout by default; an audit needs one to be sure of ending.
DEFAULT_SOLUTION_TIMEOUT = 600.0


def load_task(path: Path) -> Task:
    path = path.resolve()
    config_path = path / "task.toml"
    if not config_path.is_file():
        raise TaskError(f"no task.toml in {path}")
    try:
        config = tomllib.loads(config_path.read_text())
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise TaskError(f"cannot parse task.toml: {exc}") from exc

    environment = _table(config, "environment")
    agent = _table(config, "agent")
    verifier = _table(config, "verifier")
    solution = _table(config, "solution")
    _refuse_unsupported(path, config, environment, agent, verifier)

    docker_image = environment.get("docker_image")
    for needed in ("solution/solve.sh", "tests/test.sh"):
        if not (path / needed).is_file():
            raise TaskError(f"missing {needed}")
    if not docker_image and not (path / "environment/Dockerfile").is_file():
        raise TaskError("missing environment/Dockerfile")

    return Task(
        path=path,
        name=_table(config, "task").get("name", path.name),
        network=_has_network(environment),
        docker_image=docker_image,
        build_timeout=float(environment.get("build_timeout_sec", 600)),
        workdir=environment.get("workdir"),
        cpus=environment.get("cpus"),
        memory_mb=_memory_mb(environment),
        env=_env(environment, "environment"),
        solution_env=_env(solution, "solution"),
        solution_user=_user(agent),
        solution_timeout=float(agent.get("timeout_sec") or DEFAULT_SOLUTION_TIMEOUT),
        verifier_env=_env(verifier, "verifier"),
        verifier_user=_user(verifier),
        verifier_timeout=float(verifier.get("timeout_sec", 600)),
    )


def _refuse_unsupported(
    path: Path, config: dict, environment: dict, agent: dict, verifier: dict
) -> None:
    reasons = []
    if config.get("steps"):
        reasons.append("multi-step tasks")
    if str(environment.get("os", "linux")).lower() != "linux":
        reasons.append("non-Linux tasks")
    if verifier.get("environment_mode") == "separate" or verifier.get("environment"):
        reasons.append("separate verifier environments")
    if verifier.get("collect"):
        reasons.append("verifier collect commands")
    if (path / "environment/docker-compose.yaml").exists():
        reasons.append("docker-compose environments")
    for key in ("gpus", "tpu", "mcp_servers", "healthcheck"):
        if environment.get(key):
            reasons.append(f"environment.{key}")
    baseline = _network_mode(environment)
    if baseline not in ("public", "no-network"):
        reasons.append(f"network_mode {baseline!r}")
    for section, table in (("agent", agent), ("verifier", verifier)):
        if table.get("network_mode") not in (None, baseline):
            reasons.append(f"a different network_mode for [{section}]")
    if reasons:
        raise TaskError("not supported yet: " + ", ".join(reasons))


def _table(config: dict, key: str) -> dict:
    value = config.get(key, {})
    if not isinstance(value, dict):
        raise TaskError(f"[{key}] must be a table")
    return value


def _network_mode(environment: dict) -> str:
    if environment.get("allow_internet") is False:
        return "no-network"
    return environment.get("network_mode", "public")


def _has_network(environment: dict) -> bool:
    return _network_mode(environment) == "public"


def _memory_mb(environment: dict) -> int | None:
    if "memory" in environment:
        raise TaskError("the old 'memory' field is not supported; use memory_mb")
    return environment.get("memory_mb")


def _user(table: dict) -> str | None:
    user = table.get("user")
    return None if user is None else str(user)


def _env(table: dict, section: str) -> dict[str, str]:
    env = table.get("env", {})
    for key, value in env.items():
        # Harbor fills ${NAME} from the host. Audited tasks are untrusted, so
        # nothing from the host's environment is handed to them.
        if str(value).startswith("${"):
            raise TaskError(f"[{section}.env] {key} asks for a host variable: {value}")
    return {key: str(value) for key, value in env.items()}
