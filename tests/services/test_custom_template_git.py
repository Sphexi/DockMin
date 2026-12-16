"""Templates from a repository: create, refresh, edit the source and detach."""

import json
import shutil
import ssl
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Database
from app.git_remote.client import GitRemote
from app.git_remote.slots import GitFetchSlots
from app.registry_client.tls import SystemTrustUnavailable, no_trust_context
from app.services.activity import ActivityRecorder
from app.services.custom_template_git import CustomTemplateGitService
from app.services.custom_templates import CustomTemplateService, TemplateRejected
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GitSourceForm
from app.services.git_sync import LazyGitSnapshots
from app.services.stack_document import VariableInput
from app.wiring.templates import build_custom_template_git
from tests.crypto.helpers import FIRST_KEY, SECOND_KEY, vault_with
from tests.git_support import FakeGitRemote, conformance_drift
from tests.job_support import ADMIN, STANDARD
from tests.scheduler.support import Clock

OTHER = Principal(user_id=3, username="other-user", role="standard")
TOKEN = "template-token-sentinel"
NEW_TOKEN = "replacement-token-sentinel"
REPOSITORY = "https://git.example.test/team/app.git"
OTHER_HOST_REPOSITORY = "https://other.example.test/team/app.git"
SAME_HOST_OTHER_PATH = "https://git.example.test/team/fork.git"
PATH = "deploy/compose.yaml"
FIRST = "services:\n  api:\n    image: busybox:1.37\n"
SECOND = "services:\n  api:\n    image: busybox:1.38\n"
REFUSED = (
    "x-base: &base {restart: always}\nservices:\n  api:\n    <<: *base\n    image: busybox:1.37\n"
)
TITLE = "Api"
STEP = 5


def form(
    *, url: str = REPOSITORY, kind: str = "branch", ref: str = "main", token: str = TOKEN
) -> GitSourceForm:
    return GitSourceForm.parse(
        repository_url=url,
        ref_kind=kind,
        ref=ref if kind != "commit" else "d" * 40,
        compose_path=PATH,
        username="reader" if token else "",
        token=token,
    )


def remote_of(text: str, **options: Any) -> FakeGitRemote:
    return FakeGitRemote({PATH: text.encode()}, **options)


class Rig:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.clock = Clock()

    async def call(self, remote: FakeGitRemote | None, name: str, *args: Any, **kw: Any) -> Any:
        async with self.database.session() as session:
            recorder = ActivityRecorder(session, self.clock)
            snapshots = GitSnapshots(cast(GitRemote, remote), GitFetchSlots())
            service = CustomTemplateGitService(
                session, vault_with(FIRST_KEY), self.clock, recorder, snapshots
            )
            return await getattr(service, name)(*args, **kw)

    async def plain(self, name: str, *args: Any, **kw: Any) -> Any:
        async with self.database.session() as session:
            service = CustomTemplateService(
                session, self.clock, ActivityRecorder(session, self.clock)
            )
            return await getattr(service, name)(*args, **kw)

    async def outcome(self, remote: FakeGitRemote | None, name: str, *args: Any, **kw: Any) -> Any:
        try:
            await self.call(remote, name, *args, **kw)
        except TemplateRejected as refused:
            return refused.reason
        except ValidationFailed as refused:
            return refused.fields
        except PermissionDenied:
            return "denied"
        except ResourceNotFound:
            return "notfound"
        return "ok"

    async def plain_outcome(self, name: str, *args: Any, **kw: Any) -> Any:
        try:
            await self.plain(name, *args, **kw)
        except TemplateRejected as refused:
            return refused.reason
        return "ok"

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
        connection = self.database.connect()
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def write(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        connection = self.database.connect()
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def events(self, action: str) -> list[dict[str, Any]]:
        return [
            {**dict(row), "detail": json.loads(row["detail"]) if row["detail"] else {}}
            for row in self.rows(
                "SELECT result, target_id, detail FROM activity_event WHERE action = ? ORDER BY id",
                (action,),
            )
        ]

    def dump(self) -> str:
        connection = self.database.connect()
        try:
            return "\n".join(connection.iterdump())
        finally:
            connection.close()

    def template(self, template_id: int) -> Any:
        [row] = self.rows("SELECT * FROM custom_template WHERE id = ?", (template_id,))
        return row

    def source(self, template_id: int) -> Any:
        [row] = self.rows(
            "SELECT * FROM custom_template_git_source WHERE template_id = ?", (template_id,)
        )
        return row

    async def made(
        self, remote: FakeGitRemote | None = None, *, git_form: GitSourceForm | None = None
    ) -> tuple[int, FakeGitRemote]:
        self.clock.jump(STEP)
        remote = remote or remote_of(FIRST)
        found = await self.call(
            remote,
            "create_from_git",
            STANDARD,
            title=TITLE,
            description="",
            kind="compose",
            form=git_form or form(),
            variables=[VariableInput("MODE", "fast", False, False, 0)],
        )
        return int(found), remote


@pytest.fixture
async def rig(provisioned_template: Path, tmp_path: Path) -> AsyncIterator[Rig]:
    path = tmp_path / "dockmin.db"
    shutil.copyfile(provisioned_template, path)
    database = Database(path)
    seeded = Rig(database)
    seeded.write(
        "INSERT INTO user (username, password_hash, role, is_enabled, created_at) "
        "VALUES ('other-user', 'x', 'standard', 1, 't')"
    )
    yield seeded
    await database.aclose()


async def test_create_stores_template_and_source_together_and_audits_without_the_token(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()

    row, source = rig.template(template_id), rig.source(template_id)
    [event] = rig.events("custom_template_created")

    assert (row["compose_file"], row["owner_user_id"], row["kind"]) == (
        FIRST,
        STANDARD.user_id,
        "compose",
    )
    assert (source["stored_commit"], source["ref_name"], source["secret_kind"]) == (
        remote.commit,
        "main",
        "static",
    )
    assert source["last_check_code"] is None and source["last_checked_at"] is not None
    assert remote.read_calls[0][2] == (PATH,)
    assert remote.read_calls[0][0].token == TOKEN
    assert event["result"] == "success"
    assert (
        event["detail"].items()
        >= {
            "source": "git",
            "repository": REPOSITORY,
            "ref_kind": "branch",
            "ref": "main",
            "compose_path": PATH,
            "commit": remote.commit,
        }.items()
    )
    assert TOKEN not in rig.dump()


async def test_create_refuses_failures_without_writing_a_template_and_names_each_reason(
    rig: Rig,
) -> None:
    unreachable = remote_of(FIRST, read_failure="git_path_not_found")
    refused = remote_of(REFUSED)
    arguments: dict[str, Any] = {
        "title": TITLE,
        "description": "",
        "kind": "compose",
        "form": form(),
        "variables": [],
    }

    fetch = await rig.outcome(unreachable, "create_from_git", STANDARD, **arguments)
    construct = await rig.outcome(refused, "create_from_git", STANDARD, **arguments)
    untitled = await rig.outcome(
        remote_of(FIRST), "create_from_git", STANDARD, **(arguments | {"title": ""})
    )

    reasons = [event["detail"]["reason"] for event in rig.events("custom_template_created")]
    assert (fetch, construct, untitled) == ("git_path_not_found", "refused_construct", "invalid")
    assert reasons == ["git_path_not_found", "refused_construct", "invalid"]
    assert rig.rows("SELECT id FROM custom_template") == []
    assert rig.rows("SELECT id FROM custom_template_git_source") == []
    assert TOKEN not in rig.dump()


async def test_refresh_replaces_only_the_compose_file_and_spends_the_stored_token(
    rig: Rig,
) -> None:
    template_id, first = await rig.made()
    before = rig.template(template_id)
    newer = remote_of(SECOND)
    rig.clock.jump(STEP)

    done = await rig.call(
        newer, "refresh_from_git", STANDARD, template_id, expected_commit=first.commit
    )

    after, source = rig.template(template_id), rig.source(template_id)
    [event] = rig.events("custom_template_refreshed")
    assert done is True
    assert after["compose_file"] == SECOND
    assert (after["title"], after["variables"], after["shared"]) == (
        before["title"],
        before["variables"],
        before["shared"],
    )
    assert source["stored_commit"] == newer.commit
    assert newer.read_calls[0][0].token == TOKEN
    assert event["target_id"] == str(template_id)
    assert event["detail"]["commit_before"] == first.commit
    assert event["detail"]["commit_after"] == newer.commit
    assert {"title", "repository", "ref_kind", "ref", "compose_digest"} <= set(event["detail"])


async def test_refresh_at_the_same_commit_writes_no_row_and_a_stale_page_is_refused(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    rig.clock.jump(STEP)

    unchanged = await rig.call(
        remote, "refresh_from_git", STANDARD, template_id, expected_commit=remote.commit
    )
    stale = await rig.outcome(
        remote, "refresh_from_git", STANDARD, template_id, expected_commit="e" * 40
    )

    assert unchanged is False
    assert stale == "changed_since_review"
    assert rig.events("custom_template_refreshed")[0]["detail"]["reason"] == "changed_since_review"
    assert len(rig.events("custom_template_refreshed")) == 1
    assert rig.source(template_id)["last_checked_at"] != rig.source(template_id)["created_at"]


async def test_failed_refresh_keeps_the_text_and_records_the_code(rig: Rig) -> None:
    template_id, first = await rig.made()
    broken = remote_of(SECOND, resolve_failure="git_network")
    refused = remote_of(REFUSED)

    network = await rig.outcome(
        broken, "refresh_from_git", STANDARD, template_id, expected_commit=first.commit
    )
    stored_after_network = rig.source(template_id)["last_check_code"]
    construct = await rig.outcome(
        refused, "refresh_from_git", STANDARD, template_id, expected_commit=first.commit
    )

    assert (network, stored_after_network) == ("git_network", "git_network")
    assert (construct, rig.source(template_id)["last_check_code"]) == (
        "refused_construct",
        "refused_construct",
    )
    assert rig.template(template_id)["compose_file"] == FIRST
    assert rig.source(template_id)["stored_commit"] == first.commit
    failures = rig.events("custom_template_refreshed")
    assert [(e["result"], e["detail"]["reason"]) for e in failures] == [
        ("failure", "git_network"),
        ("failure", "refused_construct"),
    ]
    assert all("commit_after" not in e["detail"] for e in failures)
    assert TOKEN not in rig.dump()


async def test_another_user_of_a_shared_template_reaches_no_repository_and_no_source_control(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    await rig.plain("set_shared", ADMIN, template_id, shared=True)
    stamp = rig.source(template_id)["updated_at"]
    commit = remote.commit

    views = [
        await rig.call(remote, "source_view", who, template_id) for who in (STANDARD, ADMIN, OTHER)
    ]
    refresh = await rig.outcome(
        remote, "refresh_from_git", OTHER, template_id, expected_commit=commit
    )
    edit = await rig.outcome(
        remote, "update_source", OTHER, template_id, form=form(ref="dev"), expected_updated_at=stamp
    )
    detach = await rig.outcome(remote, "detach", OTHER, template_id, expected_title=TITLE)
    opened = await rig.plain("get", OTHER, template_id)
    listed = await rig.plain("page", OTHER)
    used = await rig.plain("get_for_use", OTHER, f"custom:{template_id}")
    await rig.plain("get", STANDARD, template_id)
    await rig.plain("get_for_use", STANDARD, f"custom:{template_id}")

    assert views[0] is not None and views[1] is not None and views[2] is None
    assert views[0].repository_url == REPOSITORY and views[0].has_token
    assert TOKEN not in repr(views[0])
    assert (refresh, edit, detach) == ("notfound", "notfound", "notfound")
    assert (opened.is_git, [each.id for each in listed.items], used.compose_file) == (
        True,
        [template_id],
        FIRST,
    )
    assert len(remote.resolve_calls) == 1 and len(remote.read_calls) == 1
    assert rig.source(template_id)["ref_name"] == "main"


async def test_a_template_the_user_cannot_see_is_not_found_for_the_source_view(rig: Rig) -> None:
    template_id, remote = await rig.made()

    seen = await rig.outcome(remote, "source_view", OTHER, template_id)
    missing = await rig.outcome(remote, "source_view", STANDARD, 999)

    assert (seen, missing) == ("notfound", "notfound")


async def test_edit_source_to_another_path_on_the_same_host_drops_the_token_unless_replaced(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    stamp = rig.source(template_id)["updated_at"]
    rig.clock.jump(STEP)

    await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(url=SAME_HOST_OTHER_PATH, token=NEW_TOKEN),
        expected_updated_at=stamp,
    )
    replaced = rig.source(template_id)
    stamp = replaced["updated_at"]
    rig.clock.jump(STEP)
    await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(url=REPOSITORY, token=""),
        expected_updated_at=stamp,
    )
    cleared = rig.source(template_id)

    first, second = rig.events("custom_template_git_source_updated")
    assert replaced["secret_kind"] == "static" and first["detail"]["credential_changed"] is True
    assert (cleared["secret_kind"], cleared["username"]) == ("none", None)
    assert second["detail"]["credential_cleared"] is True


async def test_edit_source_is_stored_only_and_a_new_host_drops_the_token_unless_replaced(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    stamp = rig.source(template_id)["updated_at"]
    rig.clock.jump(STEP)

    same_host = await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(ref="dev", token=""),
        expected_updated_at=stamp,
    )
    kept = rig.source(template_id)
    stamp = kept["updated_at"]
    rig.clock.jump(STEP)
    moved = await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(url=OTHER_HOST_REPOSITORY, ref="dev", token=""),
        expected_updated_at=stamp,
    )
    cleared = rig.source(template_id)
    stamp = cleared["updated_at"]
    rig.clock.jump(STEP)
    await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(url=REPOSITORY, ref="dev", token=NEW_TOKEN),
        expected_updated_at=stamp,
    )

    first, second, third = rig.events("custom_template_git_source_updated")
    assert (same_host, moved) == (True, True)
    assert (kept["ref_name"], kept["secret_kind"], kept["stored_commit"]) == (
        "dev",
        "static",
        remote.commit,
    )
    assert (cleared["secret_kind"], cleared["secret_ciphertext"], cleared["username"]) == (
        "none",
        None,
        None,
    )
    assert (first["detail"]["credential_cleared"], first["detail"]["ref_before"]) == (False, "main")
    assert (second["detail"]["credential_cleared"], second["detail"]["credential_changed"]) == (
        True,
        False,
    )
    assert third["detail"]["credential_changed"] is True
    assert len(remote.read_calls) == 1
    assert TOKEN not in json.dumps([first, second, third])
    assert TOKEN not in rig.dump() and NEW_TOKEN not in rig.dump()
    assert rig.template(template_id)["compose_file"] == FIRST


async def test_edit_source_with_no_difference_writes_no_row_and_a_stale_stamp_is_refused(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    stamp = rig.source(template_id)["updated_at"]

    unchanged = await rig.call(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(token=""),
        expected_updated_at=stamp,
    )
    stale = await rig.outcome(
        remote,
        "update_source",
        STANDARD,
        template_id,
        form=form(ref="dev"),
        expected_updated_at="earlier",
    )

    assert (unchanged, stale) == (False, "changed_since_review")
    [only] = rig.events("custom_template_git_source_updated")
    assert only["detail"]["reason"] == "changed_since_review"


async def test_detach_keeps_the_text_and_makes_it_editable_and_wrong_title_is_refused(
    rig: Rig,
) -> None:
    template_id, remote = await rig.made()
    changed = {
        "title": TITLE,
        "description": "",
        "compose_file": SECOND,
        "variables": [],
        "expected_updated_at": rig.template(template_id)["updated_at"],
    }

    managed = await rig.outcome(None, "detach", STANDARD, template_id, expected_title="Renamed")
    before_detach = await rig.plain_outcome("update", STANDARD, template_id, **changed)
    await rig.call(None, "detach", STANDARD, template_id, expected_title=TITLE)
    after_detach = await rig.plain_outcome("update", STANDARD, template_id, **changed)

    [event] = [
        e for e in rig.events("custom_template_git_source_removed") if e["result"] == "success"
    ]
    assert (managed, before_detach, after_detach) == ("changed_since_review", "git_managed", "ok")
    assert rig.rows("SELECT id FROM custom_template_git_source") == []
    assert event["detail"]["stored_commit"] == remote.commit
    assert event["detail"]["title"] == TITLE


async def test_an_administrator_refreshes_an_ownerless_template(rig: Rig) -> None:
    template_id, first = await rig.made()
    rig.write("UPDATE custom_template SET owner_user_id = NULL WHERE id = ?", (template_id,))
    newer = remote_of(SECOND)

    owner_less = await rig.outcome(
        newer, "refresh_from_git", STANDARD, template_id, expected_commit=first.commit
    )
    by_admin = await rig.outcome(
        newer, "refresh_from_git", ADMIN, template_id, expected_commit=first.commit
    )

    assert (owner_less, by_admin) == ("notfound", "ok")
    assert rig.template(template_id)["compose_file"] == SECOND


async def test_an_unreadable_stored_token_fails_the_refresh_with_a_named_reason(rig: Rig) -> None:
    template_id, first = await rig.made()
    remote = remote_of(SECOND)

    async with rig.database.session() as session:
        service = CustomTemplateGitService(
            session,
            vault_with(SECOND_KEY),
            rig.clock,
            ActivityRecorder(session, rig.clock),
            GitSnapshots(cast(GitRemote, remote), GitFetchSlots()),
        )
        with pytest.raises(TemplateRejected) as raised:
            await service.refresh_from_git(STANDARD, template_id, expected_commit=first.commit)

    assert raised.value.reason == "credential_unreadable"
    assert remote.resolve_calls == []
    assert rig.source(template_id)["last_check_code"] == "credential_unreadable"
    [event] = rig.events("custom_template_refreshed")
    assert (event["result"], event["detail"]["reason"]) == ("failure", "credential_unreadable")


async def test_the_fake_remote_matches_the_real_client_and_the_builder_injects_trust() -> None:
    drift = conformance_drift(FakeGitRemote, GitRemote)
    context = no_trust_context()
    runtime = SimpleNamespace(clock=Clock())

    service = build_custom_template_git(
        cast(Any, None),
        cast(Any, runtime),
        vault_with(FIRST_KEY),
        cast(Any, None),
        GitFetchSlots(),
        context,
    )

    snapshots = cast(LazyGitSnapshots, service._snapshots)
    await snapshots._build()
    assert drift == []
    assert snapshots._remote._trust is context


async def test_building_reads_no_trust_store_and_the_first_fetch_reads_it_off_the_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads: list[str] = []

    def unavailable() -> ssl.SSLContext:
        reads.append("loop" if threading.current_thread() is threading.main_thread() else "worker")
        raise SystemTrustUnavailable

    monkeypatch.setattr("app.services.git_sync.system_trust_context", unavailable)
    runtime = SimpleNamespace(clock=Clock())

    service = build_custom_template_git(
        cast(Any, None), cast(Any, runtime), vault_with(FIRST_KEY), cast(Any, None), GitFetchSlots()
    )
    built = reads == []
    snapshots = cast(LazyGitSnapshots, service._snapshots)
    await snapshots._build()

    assert built and reads == ["worker"]
    assert snapshots._remote._trust.cert_store_stats()["x509_ca"] == 0
