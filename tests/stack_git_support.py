"""Shared rig pieces for the tests of a stack's Git source."""

import json
from typing import Any, cast

from app.db.repositories.stack import StackRepository, StoredStack
from app.db.repositories.stack_git_source import (
    GitSourceFields,
    StackGitSourceRepository,
    StoredStackGitSource,
)
from app.git_remote.slots import GitFetchSlots
from app.services.activity import ActivityRecorder
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GitSourceForm, Snapshot
from app.services.object_inspector import EngineObjectInspector
from app.services.stack_document import CompanionFile
from app.services.stack_git import StackGitService
from app.wiring.access import build_access_services, build_host_clients
from app.wiring.stacks import build_stack_services
from tests.access_support import ENV_A
from tests.git_support import FakeGitSnapshots
from tests.stack_support import Rig

SHOP = "shop"
REPOSITORY = "https://git.example.test/team/shop.git"
OTHER_HOST_REPOSITORY = "https://mirror.example.test/team/shop.git"
COMPOSE_PATH = "deploy/compose.yaml"
BRANCH = "main"
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40
PIN = "c" * 40
USERNAME = "deploy-bot"
TOKEN = "glpat-Zq9xK-token-value"
NEW_TOKEN = "glpat-Hj4rT-newer-token"
SIMPLE = "services:\n  web:\n    image: nginx:1\n"
NEXT = "services:\n  web:\n    image: nginx:1\n    command: sleep 5\n"
PLAIN_FILE = "app.env"
OLD_PLAIN_FILE = "old.env"
SECRET_FILE = "local.key"
FILE_BODY = "KEY=1\n"
SECRET_BODY = "local-secret-content\n"


def form(
    *,
    repository_url: str = REPOSITORY,
    ref_kind: str = "branch",
    ref: str = BRANCH,
    compose_path: str = COMPOSE_PATH,
    username: str = "",
    token: str = "",
) -> GitSourceForm:
    return GitSourceForm.parse(
        repository_url=repository_url,
        ref_kind=ref_kind,
        ref=ref,
        compose_path=compose_path,
        username=username,
        token=token,
    )


def snapshot(
    commit: str = COMMIT_A, text: str = SIMPLE, files: tuple[CompanionFile, ...] = ()
) -> Snapshot:
    return Snapshot(commit, text, files)


def git_service(rig: Rig, snapshots: FakeGitSnapshots) -> StackGitService:
    """The Git service of a new request, reading through the fake snapshot service."""
    recorder = ActivityRecorder(rig.db, rig.clock)
    inspector = EngineObjectInspector(build_host_clients(rig.db, rig.runtime, rig.engine))
    access = build_access_services(rig.db, rig.runtime, inspector, recorder)
    services = build_stack_services(
        rig.db,
        rig.database,
        rig.runtime,
        rig.engine,
        rig.registry.registries,
        access,
        inspector,
        recorder,
        git_slots=GitFetchSlots(),
        git_snapshots=cast(GitSnapshots, snapshots),
    )
    assert services.git is not None
    return services.git


def stacks(rig: Rig) -> StackRepository:
    return StackRepository(rig.db, rig.registry.vault, rig.clock)


def sources(rig: Rig) -> StackGitSourceRepository:
    return StackGitSourceRepository(rig.db, rig.registry.vault, rig.clock)


async def stored(rig: Rig, name: str = SHOP) -> StoredStack:
    row = await stacks(rig).get(ENV_A, name)
    assert row is not None
    return row


async def source_of(rig: Rig, name: str = SHOP) -> StoredStackGitSource:
    found = await sources(rig).get((await stored(rig, name)).id)
    assert found is not None
    return found


def fields(ref_kind: str = "branch", ref: str = BRANCH, url: str = REPOSITORY) -> GitSourceFields:
    return GitSourceFields(
        repository_url=url,
        ref_kind=ref_kind,  # type: ignore[arg-type]
        ref=ref,
        compose_path=COMPOSE_PATH,
        username=None,
    )


async def make_git_backed(
    rig: Rig, *, stored_commit: str = COMMIT_A, ref_kind: str = "branch", ref: str = BRANCH
) -> int:
    stack_id = (await stored(rig)).id
    await sources(rig).insert(stack_id, fields(ref_kind, ref), token=None)
    await sources(rig).record_store(stack_id, commit=stored_commit)
    return stack_id


async def every_row_text(rig: Rig) -> str:
    """Everything the product stored about the activity and the sources, as one text."""
    events = await rig.db.fetch_limited("SELECT * FROM activity_event", (), limit=1000)
    sources_ = await rig.db.fetch_limited(
        "SELECT repository_url, ref_kind, ref_name, compose_path, username, stored_commit, "
        "remote_commit, deployed_commit, last_checked_at, last_check_code FROM stack_git_source",
        (),
        limit=1000,
    )
    rows: list[Any] = [dict(row) for row in (*events, *sources_)]
    return json.dumps(rows, default=str)
