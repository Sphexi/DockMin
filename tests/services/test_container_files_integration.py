"""ContainerFilesService against a real local Docker daemon; skips when there is none."""

import gzip
import io
import subprocess
import sys
import tarfile
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.auth.services import AuthRuntime
from app.crypto.vault import Vault
from app.db.engine import Session
from app.db.repositories.environment_tls import EnvironmentTlsRepository
from app.docker_engine.registry import EngineClientRegistry
from app.docker_engine.transport import DEFAULT_SOCKET_PATH, UnixSocketSettings
from app.services.activity import ActivityRecorder
from app.services.container_files import (
    ContainerFileRefused,
    ContainerFileSlots,
    ContainerFilesService,
    DownloadStream,
)
from app.services.object_inspector import EngineObjectInspector
from app.services.object_locks import ObjectLockRegistry, StreamSlots
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.containers import build_container_files
from tests.access_support import ADMIN, ENV_A
from tests.auth_support import FakeClock
from tests.docker_engine.tls_material import valid_material
from tests.environment_support import FakeEngineRuntime, RecordingPoker, ScriptedProbes
from tests.object_support import rows_of

pytestmark = [pytest.mark.integration, pytest.mark.xdist_group("docker-host-integration")]

IMAGE = "busybox:1.37"
CONTAINER = "dockmin-it-files"
VOLUME = "dockmin-it-files-vol"
STARTED = "container_file_download_started"
FINISHED = "container_file_downloaded"
DOCKER_SECONDS = 60
FILE_TEXT = "volume file\n"
NESTED_TEXT = "nested file\n"
SEED_COMMAND = (
    "mkdir -p /data/site/inner && "
    f"printf '{FILE_TEXT}' > /data/file.txt && "
    f"printf '{NESTED_TEXT}' > /data/site/inner/nested.txt && "
    "ln -s /etc/hostname /data/link"
)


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


@dataclass(frozen=True, slots=True)
class LiveContainer:
    id: str
    service: ContainerFilesService
    db: Session


def _remove_objects() -> None:
    _docker("rm", "--force", CONTAINER, check=False)
    _docker("volume", "rm", "--force", VOLUME, check=False)


@pytest.fixture
def live_container() -> Iterator[str]:
    reason = _host_ready()
    if reason is not None:
        pytest.skip(reason)
    _remove_objects()
    try:
        _docker("volume", "create", VOLUME)
        started = _docker(
            "run",
            "--detach",
            "--name",
            CONTAINER,
            "--volume",
            f"{VOLUME}:/data",
            IMAGE,
            "sleep",
            "300",
        )
        _docker("exec", CONTAINER, "sh", "-c", SEED_COMMAND)
        yield started.stdout.strip()
    finally:
        _remove_objects()


@pytest.fixture
async def live(
    live_container: str,
    db: Session,
    runtime: AuthRuntime,
    clock: FakeClock,
    vault: Vault,
    tls_workdir: Path,
) -> AsyncIterator[LiveContainer]:
    registry = EngineClientRegistry(
        lambda settings: UnixSocketSettings(DEFAULT_SOCKET_PATH).create_transport()
    )
    material = valid_material()
    await EnvironmentTlsRepository(db, vault, clock).replace(
        ENV_A,
        ca_certificate=material.ca,
        client_certificate=material.cert,
        client_key=material.key,
    )
    engine = FakeEngineRuntime(
        registry=registry,
        probes=ScriptedProbes(),
        refresher=RecordingPoker(),
        vault=vault,
        locks=ObjectLockRegistry(clock),
        stream_slots=StreamSlots(),
    )
    recorder = ActivityRecorder(db, clock)
    inspector = EngineObjectInspector(build_host_clients(db, runtime, engine.as_runtime()))
    access = build_access_services(db, runtime, inspector, recorder)
    service = build_container_files(access.authoriser, inspector, recorder, ContainerFileSlots())
    try:
        yield LiveContainer(live_container, service, db)
    finally:
        await registry.aclose()


async def _collect(stream: DownloadStream) -> bytes:
    chunks = [chunk async for chunk in stream.body]
    await stream.aclose()
    return b"".join(chunks)


async def test_a_real_container_lists_and_downloads_files_and_directories_and_records_rows(
    live: LiveContainer,
) -> None:
    service, container = live.service, live.id

    root = await service.list(ADMIN, ENV_A, container, "/")
    data = await service.list(ADMIN, ENV_A, container, "/data")
    site = await service.list(ADMIN, ENV_A, container, "/data/site")
    file_stream = await service.download(ADMIN, ENV_A, container, "/data/file.txt")
    file_bytes = await _collect(file_stream)
    directory_stream = await service.download(ADMIN, ENV_A, container, "/data/site")
    directory_bytes = await _collect(directory_stream)
    with pytest.raises(ContainerFileRefused) as link_refusal:
        await service.download(ADMIN, ENV_A, container, "/data/link")
    with pytest.raises(ContainerFileRefused) as missing_refusal:
        await service.download(ADMIN, ENV_A, container, "/data/absent")

    assert {"data", "etc"} <= {e.name for e in root.entries}
    assert [(e.name, e.kind) for e in data.entries] == [
        ("site", "directory"),
        ("file.txt", "regular"),
        ("link", "symlink"),
    ]
    link = next(e for e in data.entries if e.name == "link")
    assert link.link_target == "/etc/hostname"
    assert [(e.name, e.kind) for e in site.entries] == [("inner", "directory")]
    assert file_bytes == FILE_TEXT.encode()
    assert file_stream.filename == "file.txt"
    assert file_stream.size == len(FILE_TEXT)
    assert directory_stream.filename == "site.tar.gz"
    with tarfile.open(fileobj=io.BytesIO(gzip.decompress(directory_bytes))) as archive:
        members = {m.name.rstrip("/"): m for m in archive.getmembers()}
        nested = archive.extractfile(members["site/inner/nested.txt"])
        assert nested is not None
        assert nested.read() == NESTED_TEXT.encode()
    assert {"site", "site/inner", "site/inner/nested.txt"} <= set(members)
    assert link_refusal.value.reason == "symlink"
    assert missing_refusal.value.reason == "missing"

    started = await rows_of(live.db, STARTED)
    finished = await rows_of(live.db, FINISHED)
    assert [r["result"] for r in started].count("success") == 2
    assert [r["result"] for r in finished] == ["success", "success"]
    assert all(r["target_id"] == container[:64] for r in finished)
    assert any(r["result"] != "success" for r in started)
