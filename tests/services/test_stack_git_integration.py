"""A Git-backed stack deployed by the host's Compose on a real local Docker daemon.

The repository is served by a loopback HTTPS fixture; skips when there is no daemon, no
`busybox:1.37`, or no Compose at the supported version.
"""

import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest

from app.auth.services import AuthRuntime
from app.crypto.vault import Vault
from app.db.engine import Database, Session
from app.db.repositories.stack import StackRepository
from app.db.repositories.stack_git_source import StackGitSourceRepository
from app.docker_engine.registry import EngineClientRegistry
from app.docker_engine.transport import DEFAULT_SOCKET_PATH, UnixSocketSettings
from app.git_remote.client import GitRemote
from app.git_remote.slots import GitFetchSlots
from app.services.activity import ActivityRecorder
from app.services.compose_setup import ComposeRuntime
from app.services.engine_setup import EngineRuntime
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GitSourceForm
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import ObjectLockRegistry, StreamSlots
from app.services.stack_jobs import StackJobRegistry
from app.services.terminals import TerminalTickets
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.stacks import StackServices, build_stack_services
from tests.access_support import ADMIN, ENV_B
from tests.auth_support import FakeClock
from tests.environment_support import RecordingPoker, ScriptedProbes
from tests.git_remote.fixture_server import GitFixtureServer
from tests.object_support import rows_of
from tests.registry_support import build_rig

pytestmark = [pytest.mark.integration, pytest.mark.xdist_group("docker-host-integration")]

IMAGE = "busybox:1.37"
STACK = "dockmin-it-git"
CONTAINER = f"{STACK}-web-1"
NETWORK = f"{STACK}_default"
COMPOSE_PATH = "deploy/compose.yaml"
BRANCH = "main"
DOCKER_SECONDS = 60
OPERATION_SECONDS = 120.0
STORED_ACTION = "stack_updated"
FIRST_VERSION = "one"
SECOND_VERSION = "two"


def _compose_file(version: str) -> bytes:
    return (
        "services:\n"
        "  web:\n"
        f"    image: {IMAGE}\n"
        '    command: ["sleep", "300"]\n'
        "    environment:\n"
        f"      CONTENT_VERSION: {version}\n"
    ).encode()


def _docker(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *arguments],
        capture_output=True,
        text=True,
        timeout=DOCKER_SECONDS,
        check=check,
    )


def _host_ready() -> str | None:
    if sys.platform == "win32" or not Path(DEFAULT_SOCKET_PATH).is_socket():
        return "no local Docker socket"
    try:
        if _docker("image", "inspect", IMAGE, check=False).returncode != 0:
            return f"{IMAGE} is not present"
    except (OSError, subprocess.TimeoutExpired):
        return "the docker command is not usable"
    return None


def _remove_objects() -> None:
    _docker("rm", "--force", CONTAINER, check=False)
    _docker("network", "rm", NETWORK, check=False)


def _deployed_version() -> str:
    environment = _docker(
        "inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", CONTAINER
    ).stdout.splitlines()
    return next(
        line.split("=", 1)[1] for line in environment if line.startswith("CONTENT_VERSION=")
    )


def _form(repository: str, ref_kind: str, ref: str) -> GitSourceForm:
    return GitSourceForm.parse(
        repository_url=repository,
        ref_kind=ref_kind,
        ref=ref,
        compose_path=COMPOSE_PATH,
    )


@dataclass(frozen=True, slots=True)
class Host:
    services: StackServices
    stacks: StackRepository
    sources: StackGitSourceRepository
    db: Session


@pytest.fixture
def clean_host() -> Iterator[None]:
    reason = _host_ready()
    if reason is not None:
        pytest.skip(reason)
    _remove_objects()
    try:
        yield
    finally:
        _remove_objects()


@pytest.fixture
def git_server(tmp_path: Path, permit_loopback: None) -> Iterator[GitFixtureServer]:
    server = GitFixtureServer(tmp_path).start()
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
async def host(
    clean_host: None,
    git_server: GitFixtureServer,
    db: Session,
    tmp_path: Path,
    runtime: AuthRuntime,
    clock: FakeClock,
    vault: Vault,
) -> AsyncIterator[Host]:
    database = Database(tmp_path / "dockmin.db")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    compose = ComposeRuntime(data_dir=data_dir, configured=None, timeout_seconds=OPERATION_SECONDS)
    await compose.detect()
    if not compose.supported:
        await compose.aclose()
        pytest.skip(f"Compose is missing or below the supported version: {compose.version_text}")
    daemons = EngineClientRegistry(
        lambda settings: UnixSocketSettings(DEFAULT_SOCKET_PATH).create_transport()
    )
    registry = build_rig(database=database, db=db, runtime=runtime, clock=clock, vault=vault)
    engine = EngineRuntime(
        registry=daemons,
        probes=ScriptedProbes(),  # type: ignore[arg-type]
        refresher=RecordingPoker(),  # type: ignore[arg-type]
        snapshots=None,  # type: ignore[arg-type]
        vault=vault,
        snapshot_interval=timedelta(minutes=1),
        locks=ObjectLockRegistry(clock),
        stream_slots=StreamSlots(),
        terminal_tickets=TerminalTickets(),
        attach_locks=ObjectLockRegistry(clock),
        compose=compose,
        stack_jobs=StackJobRegistry(clock),
    )
    recorder = ActivityRecorder(db, clock)
    inspector = EngineObjectInspector(build_host_clients(db, runtime, engine))
    access = build_access_services(db, runtime, inspector, recorder)
    slots = GitFetchSlots()
    snapshots = GitSnapshots(GitRemote(trust=git_server.trust), slots)
    services = build_stack_services(
        db,
        database,
        runtime,
        engine,
        registry.registries,
        access,
        inspector,
        recorder,
        git_slots=slots,
        git_snapshots=snapshots,
    )
    try:
        yield Host(
            services,
            StackRepository(db, vault, clock),
            StackGitSourceRepository(db, vault, clock),
            db,
        )
    finally:
        await engine.stack_jobs.aclose()
        await registry.http.aclose()
        await compose.aclose()
        await daemons.aclose()


async def test_a_git_backed_stack_deploys_then_follows_a_pin_through_pull_and_redeploy(
    host: Host, git_server: GitFixtureServer
) -> None:
    first = git_server.commit({COMPOSE_PATH: _compose_file(FIRST_VERSION)}, message="first")
    second = git_server.commit(
        {COMPOSE_PATH: _compose_file(SECOND_VERSION)}, parents=[first], message="second"
    )
    git_server.point_branch(BRANCH, second)
    repository = git_server.url()
    git = host.services.git
    assert git is not None

    created = await git.create_from_git(
        ADMIN, ENV_B, name=STACK, form=_form(repository, "branch", BRANCH)
    )
    created_source = await host.sources.get(created.stack_id)
    await host.services.actions.deploy(ADMIN, ENV_B, STACK)
    deployed_from_branch = _deployed_version()
    deployed_source = await host.sources.get(created.stack_id)
    assert created_source is not None and deployed_source is not None

    await git.update_source(
        ADMIN,
        ENV_B,
        STACK,
        form=_form(repository, "commit", first),
        expected_updated_at=deployed_source.updated_at,
    )
    pulled = await git.pull_from_git(
        ADMIN, ENV_B, STACK, expected_commit=deployed_source.stored_commit or ""
    )
    stored_after_pull = await host.stacks.get(ENV_B, STACK)
    running_after_pull = _deployed_version()
    await host.services.actions.redeploy(ADMIN, ENV_B, STACK)
    running_after_redeploy = _deployed_version()
    final_source = await host.sources.get(created.stack_id)

    assert created_source.stored_commit == second
    assert deployed_from_branch == SECOND_VERSION
    assert deployed_source.deployed_commit == second
    assert (pulled.changed, pulled.commit) == (True, first)
    assert stored_after_pull is not None
    assert f"CONTENT_VERSION: {FIRST_VERSION}" in stored_after_pull.compose_file
    assert running_after_pull == SECOND_VERSION
    assert running_after_redeploy == FIRST_VERSION
    assert final_source is not None
    assert (final_source.stored_commit, final_source.deployed_commit) == (first, first)
    assert [r["result"] for r in await rows_of(host.db, "stack_deployed")] == ["success"]
    assert [r["result"] for r in await rows_of(host.db, STORED_ACTION)][-1] == "success"
    assert [method for method, _ in git_server.state.requests].count("POST") >= 3
