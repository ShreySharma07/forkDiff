"""Run untrusted task code in a throwaway sandbox.

`Sandbox` and `SandboxProvider` are the only surface the rest of ForkDiff uses,
so a second backend (such as a process sandbox on Kaggle) can be added later.
"""

import io
import subprocess
import tarfile
import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .task import Task

MAX_READ_BYTES = 1_000_000
CONTROL_TIMEOUT = 120.0
_DOCKER_ERRORS = (
    "Error response from daemon",
    "OCI runtime",
    "Cannot connect to the Docker daemon",
    "failed to connect to the docker API",
)


class SandboxError(Exception):
    """The sandbox itself failed, which says nothing about the task."""


class SandboxTimeout(Exception):
    """A command ran past its time limit."""


@dataclass(frozen=True)
class ExecResult:
    exit_code: int
    output: str


class Sandbox(Protocol):
    def exec(
        self,
        command: str,
        *,
        env: dict[str, str] | None = None,
        user: str | None = None,
        timeout: float = CONTROL_TIMEOUT,
    ) -> ExecResult: ...

    def upload(self, source: Path, target: str) -> None: ...

    def read_file(self, path: str) -> bytes | None: ...


class SandboxProvider(Protocol):
    def prepare(self) -> None:
        """Do the slow one-off work, such as building an image."""

    def fresh(self, *, network: bool) -> AbstractContextManager[Sandbox]:
        """A new sandbox that shares no state with any earlier one."""


class DockerProvider:
    def __init__(self, task: Task) -> None:
        self._task = task
        self._image = task.docker_image or f"forkdiff-audit:{uuid.uuid4().hex[:12]}"

    def prepare(self) -> None:
        if self._task.docker_image:
            command = ["pull", "--quiet", self._image]
        else:
            command = ["build", "--quiet", "-t", self._image, str(self._task.environment_dir)]
        try:
            _docker(command, timeout=self._task.build_timeout)
        except SandboxTimeout as exc:
            raise SandboxError(f"image build or pull timed out: {exc}") from exc

    def fresh(self, *, network: bool) -> "DockerSandbox":
        return DockerSandbox(self._task, self._image, network)

    def cleanup(self) -> None:
        if not self._task.docker_image:
            subprocess.run(["docker", "image", "rm", "-f", self._image], capture_output=True)


class DockerSandbox:
    def __init__(self, task: Task, image: str, network: bool) -> None:
        self._name = f"forkdiff-{uuid.uuid4().hex[:12]}"
        self._workdir = task.workdir
        command = ["run", "-d", "--init", "--name", self._name, "--pids-limit", "4096"]
        if not network:
            command += ["--network", "none"]
        if task.cpus:
            command += ["--cpus", str(task.cpus)]
        if task.memory_mb:
            command += ["--memory", f"{task.memory_mb}m"]
        for key, value in task.env.items():
            command += ["-e", f"{key}={value}"]
        # Like Harbor, replace the image's command but keep its entrypoint.
        self._start = [*command, image, "sh", "-c", "sleep infinity"]

    def __enter__(self) -> "DockerSandbox":
        try:
            _docker(self._start)
        except BaseException as exc:
            self._remove()
            if isinstance(exc, SandboxTimeout):
                raise SandboxError(f"container did not start: {exc}") from exc
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self._remove()

    def exec(
        self,
        command: str,
        *,
        env: dict[str, str] | None = None,
        user: str | None = None,
        timeout: float = CONTROL_TIMEOUT,
    ) -> ExecResult:
        args = ["docker", "exec"]
        if self._workdir:
            args += ["-w", self._workdir]
        if user is not None:
            args += ["-u", user]
        for key, value in (env or {}).items():
            args += ["-e", f"{key}={value}"]
        result = _run([*args, self._name, "bash", "-c", command], timeout)
        errors = result.stderr.decode(errors="replace")
        if result.returncode != 0 and errors.lstrip().startswith(_DOCKER_ERRORS):
            raise SandboxError(errors.strip())
        return ExecResult(result.returncode, result.stdout.decode(errors="replace") + errors)

    def upload(self, source: Path, target: str) -> None:
        # The archive is built here, not by `docker cp`, so files belong to root
        # and host ownership does not leak in.
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            archive.add(source, arcname=target.lstrip("/"), filter=_as_root)
        _docker(["cp", "-", f"{self._name}:/"], stdin=buffer.getvalue())

    def read_file(self, path: str) -> bytes | None:
        """Contents of a regular file, or None if there is no such file."""
        process = subprocess.Popen(
            ["docker", "cp", f"{self._name}:{path}", "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            assert process.stdout and process.stderr
            # Room for the tar header; a huge file is cut off, never buffered whole.
            data = process.stdout.read(MAX_READ_BYTES + 10_240)
            if not data:
                errors = process.stderr.read().decode(errors="replace").strip()
                if "Could not find the file" in errors:
                    return None
                raise SandboxError(errors or f"could not read {path}")
        finally:
            process.kill()
            process.communicate()
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            member = archive.next()
            if member is None or not member.isreg():
                return None
            if member.size > MAX_READ_BYTES:
                return b""
            content = archive.extractfile(member)
            return content.read() if content else None

    def _remove(self) -> None:
        subprocess.run(["docker", "rm", "-f", "-v", self._name], capture_output=True)


def _as_root(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _run(
    args: list[str], timeout: float, stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(args, input=stdin, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise SandboxTimeout(f"no result after {timeout:g} s") from exc
    except FileNotFoundError as exc:
        raise SandboxError("the docker command is not installed") from exc


def _docker(
    args: list[str], timeout: float = CONTROL_TIMEOUT, stdin: bytes | None = None
) -> None:
    result = _run(["docker", *args], timeout, stdin)
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip()
        raise SandboxError(f"docker {args[0]} failed: {message[-2000:]}")
