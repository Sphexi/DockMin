"""stack-git-syncer and webhook sync: redeploying Git-backed Compose stacks from a moved ref."""

import asyncio
import ssl
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from app.config import Settings
from app.db.repositories.resource_control import canonical_stack_key
from app.db.repositories.stack import StackRepository
from app.db.repositories.stack_git_source import (
    GitSourceFields,
    StackGitSourceRepository,
    StoredStackGitSource,
)
from app.git_remote.spec import GitSourceSpec
from app.registry_client.tls import SystemTrustUnavailable
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import Snapshot
from app.services.git_sync import SourceUnavailable, StackGitFetcher
from app.services.object_locks import ObjectKey
from app.services.stack_document import ComposeDocumentRejected
from app.subsystems.stack_git_syncer import NAME, StackGitSyncer
from app.subsystems.webhook_receiver import WebhookReceiver
from tests.access_support import ENV_A
from tests.automation_support import Subject, counts, detail_of
from tests.git_support import FakeGitSnapshots
from tests.self_support import Held, home_identity
from tests.stack_support import Rig, project_box, read_records, seed_stack_row
from tests.updater_support import CALLER_ADDRESS, ISSUED_AT, PENDING_CALLS, RECEIVER

SHOP = "shop"
PLAIN = "plain"
PINNED = "pinned"
REPOSITORY = "https://git.example.test/team/shop.git"
COMPOSE_PATH = "deploy/compose.yaml"
EDITED_AT = "2030-01-01T00:00:00Z"
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40
PIN = "c" * 40
TOKEN = "token-value"
USERNAME = "deploy-user"
NEXT_MARKER = "# next"
REDEPLOYED = "stack_redeployed"


def stack_file(record: Path, *, extra: str = "") -> str:
    return f"services:\n  web:\n    image: nginx:1\n{extra}x-fake:\n  record: {record}\n"


def selector(*names: str) -> dict[str, Any]:
    return {"kind": "stack", "names": list(names or (SHOP,))}


def pattern(*patterns: str) -> dict[str, Any]:
    return {"kind": "stack_pattern", "patterns": list(patterns)}


def up_calls(record: Path) -> list[str]:
    return [call["cmd"] for call in read_records(record) if call["cmd"] == "up"]


def verbs(snapshots: FakeGitSnapshots) -> list[str]:
    return [call[0] for call in snapshots.calls]


def fields(ref_kind: str = "branch", ref: str = "main") -> GitSourceFields:
    return GitSourceFields(
        repository_url=REPOSITORY,
        ref_kind=ref_kind,  # type: ignore[arg-type]
        ref=ref,
        compose_path=COMPOSE_PATH,
        username=None,
    )


@dataclass(slots=True)
class Shop:
    subject: Subject
    snapshots: FakeGitSnapshots
    record: Path
    held: Held
    stack_id: int

    @property
    def rig(self) -> Rig:
        return cast(Rig, self.subject.rig)

    @property
    def db(self) -> Any:
        return self.rig.db

    def sources(self) -> StackGitSourceRepository:
        return StackGitSourceRepository(self.db, self.rig.registry.vault, self.rig.clock)

    async def source(self) -> StoredStackGitSource:
        found = await self.sources().get(self.stack_id)
        assert found is not None
        return found

    async def compose_file(self) -> str:
        row = await StackRepository(self.db, self.rig.registry.vault, self.rig.clock).get(
            ENV_A, SHOP
        )
        assert row is not None
        return row.compose_file

    async def seed(self, name: str, *, source: GitSourceFields | None = None) -> int:
        seeded = await seed_stack_row(self.rig, ENV_A, name, stack_file(self.record))
        await self.db.execute(
            "UPDATE stack SET deployed_file_digest = compose_file_digest, "
            "deployed_inputs_digest = inputs_digest WHERE name = ?",
            (name,),
        )
        if source is not None:
            await self.sources().insert(seeded.stack_id, source, token=None)
        return seeded.stack_id

    def rows(self, action: str = REDEPLOYED) -> list[dict[str, Any]]:
        return self.subject.events(action)

    def webhook(self) -> None:
        subject = self.subject
        fetcher = StackGitFetcher(snapshots=cast(GitSnapshots, self.snapshots))
        subject.subsystem = WebhookReceiver(subject.deps, self_identity=self.held, fetcher=fetcher)
        subject.name = RECEIVER

    async def arm_webhook(self, rule_id: int) -> None:
        await self.db.execute(
            "INSERT INTO webhook (rule_id, token_prefix, token_hash, issued_at, pending_calls, "
            "last_call_address) VALUES (?, ?, ?, ?, ?, ?)",
            (rule_id, "abcd1234", "0" * 64, ISSUED_AT, PENDING_CALLS, CALLER_ADDRESS),
        )


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "compose-record.jsonl"


@pytest.fixture
async def shop(stack_rig: Rig, settings: Settings, record: Path) -> Shop:
    held = Held()
    snapshots = FakeGitSnapshots(
        Snapshot(COMMIT_B, stack_file(record, extra=f"{NEXT_MARKER}\n"), ()),
        resolved=COMMIT_B,
    )
    fetcher = StackGitFetcher(snapshots=cast(GitSnapshots, snapshots))
    subject = Subject(
        stack_rig,
        settings,
        lambda deps: StackGitSyncer(deps, self_identity=held, fetcher=fetcher),
    )
    built = Shop(subject, snapshots, record, held, 0)
    built.stack_id = await built.seed(SHOP, source=fields())
    await built.sources().record_store(built.stack_id, commit=COMMIT_A)
    await built.sources().record_deploy(built.stack_id, commit=COMMIT_A)
    project_box(subject.host, 1, SHOP, "web", state="running")
    project_box(subject.host, 2, SHOP, "worker", state="running")
    await asyncio.to_thread(record.unlink, missing_ok=True)
    return built


async def test_a_moved_branch_is_redeployed_under_the_rule_and_run(shop: Shop) -> None:
    rule_id, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    detail = counts(result)
    [row] = shop.rows()
    source = await shop.source()
    assert (result.outcome, result.attempted) == ("success", 1)
    assert (detail["synced"], detail["matched"], detail["unchanged"], detail["failed"]) == (
        1,
        1,
        0,
        0,
    )
    assert (detail["targets"], detail["target_outcomes"]) == (SHOP, f"{SHOP}: done")
    assert (row["actor_type"], row["actor_subsystem"], row["rule_id"]) == (
        "subsystem",
        NAME,
        rule_id,
    )
    assert row["job_run_id"] is not None and row["result"] == "success"
    assert detail_of(row)["trigger"] == "git"
    assert (detail_of(row)["commit_before"], detail_of(row)["commit_after"]) == (
        COMMIT_A,
        COMMIT_B,
    )
    assert (source.stored_commit, source.deployed_commit) == (COMMIT_B, COMMIT_B)
    assert NEXT_MARKER in await shop.compose_file()
    assert up_calls(shop.record) == ["up"]
    assert verbs(shop.snapshots) == ["resolve", "take"]


async def test_a_plain_stack_and_a_pinned_stack_are_skipped_with_no_fetch_in_a_real_and_a_dry_run(
    shop: Shop,
) -> None:
    await shop.seed(PLAIN)
    pinned_id = await shop.seed(PINNED, source=fields("commit", PIN))
    updated_before = (await shop.sources().get(pinned_id)).updated_at  # type: ignore[union-attr]
    _, job = await shop.subject.rule(selector(PLAIN, PINNED))

    real = await shop.subject.run(job)
    dry = await shop.subject.run(job, dry=True)

    for result in (real, dry):
        detail = counts(result)
        assert (result.outcome, result.attempted) == ("success", 0)
        assert (detail["not_git_backed"], detail["commit_pinned"]) == (1, 1)
        assert set(detail["target_outcomes"].split(", ")) == {
            f"{PLAIN}: skipped (not_git_backed)",
            f"{PINNED}: skipped (commit_pinned)",
        }
    pinned = await shop.sources().get(pinned_id)
    assert pinned is not None and pinned.updated_at == updated_before
    assert shop.snapshots.calls == [] and shop.rows() == []
    assert shop.subject.subsystem_events() == []


async def test_a_dry_run_resolves_the_ref_only_and_reports_what_it_would_sync(shop: Shop) -> None:
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job, dry=True)

    detail = counts(result)
    assert (result.outcome, result.attempted) == ("success", 0)
    assert (detail["would_sync_count"], detail["would_sync"]) == (1, SHOP)
    assert verbs(shop.snapshots) == ["resolve"]
    assert shop.rows() == [] and up_calls(shop.record) == []
    assert NEXT_MARKER not in await shop.compose_file()
    assert (await shop.source()).deployed_commit == COMMIT_A


async def test_a_commit_that_is_already_stored_and_deployed_is_skipped_unchanged(
    shop: Shop,
) -> None:
    shop.snapshots.resolved = COMMIT_A
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    detail = counts(result)
    assert (result.outcome, result.attempted) == ("success", 0)
    assert (detail["unchanged"], detail["synced"]) == (1, 0)
    assert detail["target_outcomes"] == f"{SHOP}: skipped (unchanged)"
    assert verbs(shop.snapshots) == ["resolve"] and shop.rows() == []


async def test_a_pending_edit_and_stopped_containers_each_skip_the_stack_after_the_check(
    shop: Shop,
) -> None:
    _, job = await shop.subject.rule(selector())
    await shop.db.execute(
        "UPDATE stack SET deployed_file_digest = ? WHERE name = ?", ("f" * 64, SHOP)
    )
    pending = await shop.subject.run(job)
    await shop.db.execute(
        "UPDATE stack SET deployed_file_digest = compose_file_digest WHERE name = ?", (SHOP,)
    )
    next(iter(shop.subject.host.boxes.values())).state = "exited"
    partly = await shop.subject.run(job)
    for box in shop.subject.host.boxes.values():
        box.state = "exited"

    stopped = await shop.subject.run(job)

    assert counts(pending)["pending_changes"] == 1
    assert counts(partly)["partly_stopped"] == 1
    assert counts(stopped)["not_running"] == 1
    assert [r.outcome for r in (pending, partly, stopped)] == ["success"] * 3
    assert verbs(shop.snapshots) == ["resolve"] * 3
    assert shop.rows() == [] and up_calls(shop.record) == []


async def test_a_stack_dockmin_runs_in_is_skipped_before_anything_is_fetched(shop: Shop) -> None:
    shop.held.identity = home_identity(compose_project=SHOP)
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    assert (result.outcome, result.attempted) == ("success", 0)
    assert counts(result)["self_protected"] == 1
    assert shop.snapshots.calls == [] and shop.rows() == []


async def test_a_stack_a_user_just_acted_on_suppresses_the_run_before_any_fetch(
    shop: Shop,
) -> None:
    shop.subject.suppressions.note(ObjectKey(ENV_A, "stack", canonical_stack_key(SHOP)))
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    assert (result.outcome, result.reason) == ("skipped", "suppressed")
    assert shop.snapshots.calls == [] and shop.rows() == []


async def test_a_fetch_failure_is_the_targets_outcome_and_leaves_the_stack_as_it_was(
    shop: Shop,
) -> None:
    shop.snapshots.failure = "git_auth_failed"
    before = await shop.compose_file()
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    detail = counts(result)
    assert (result.outcome, result.reason, result.attempted) == (
        "failure",
        "git_auth_failed",
        0,
    )
    assert detail["failed"] == 1
    assert detail["target_outcomes"] == f"{SHOP}: failed (git_auth_failed)"
    assert await shop.compose_file() == before
    assert shop.rows() == [] and up_calls(shop.record) == []
    assert (await shop.source()).stored_commit == COMMIT_A


async def test_a_stack_pinned_after_the_check_is_skipped_commit_pinned_not_failed(
    shop: Shop,
) -> None:
    class PinsOnTake(FakeGitSnapshots):
        async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
            await shop.db.execute(
                "UPDATE stack_git_source SET ref_kind = 'commit', ref_name = ? WHERE stack_id = ?",
                (PIN, shop.stack_id),
            )
            return await super().take(spec, user_id=user_id, compose_path=compose_path)

    racing = PinsOnTake(shop.snapshots.snapshot, resolved=COMMIT_B)
    shop.subject.subsystem = StackGitSyncer(
        shop.subject.deps,
        self_identity=shop.held,
        fetcher=StackGitFetcher(snapshots=cast(GitSnapshots, racing)),
    )
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    detail = counts(result)
    assert (result.outcome, detail["commit_pinned"], detail["failed"]) == ("success", 1, 0)
    assert detail["target_outcomes"] == f"{SHOP}: skipped (commit_pinned)"
    assert up_calls(shop.record) == []
    assert (await shop.source()).stored_commit == COMMIT_A


async def test_a_source_edited_after_the_check_is_skipped_as_changed_not_failed(
    shop: Shop,
) -> None:
    class EditsOnTake(FakeGitSnapshots):
        async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
            await shop.db.execute(
                "UPDATE stack_git_source SET ref_name = 'elsewhere', updated_at = ? "
                "WHERE stack_id = ?",
                (EDITED_AT, shop.stack_id),
            )
            return await super().take(spec, user_id=user_id, compose_path=compose_path)

    racing = EditsOnTake(shop.snapshots.snapshot, resolved=COMMIT_B)
    shop.subject.subsystem = StackGitSyncer(
        shop.subject.deps,
        self_identity=shop.held,
        fetcher=StackGitFetcher(snapshots=cast(GitSnapshots, racing)),
    )
    _, job = await shop.subject.rule(selector())

    result = await shop.subject.run(job)

    detail = counts(result)
    assert (result.outcome, detail["failed"]) == ("success", 0)
    assert detail["target_outcomes"] == f"{SHOP}: skipped (changed_since_review)"
    assert up_calls(shop.record) == []
    assert (await shop.source()).stored_commit == COMMIT_A


async def test_each_fetch_records_the_remote_commit_or_the_failure_code_and_a_dry_run_records_none(
    shop: Shop,
) -> None:
    _, job = await shop.subject.rule(selector())
    dry = await shop.subject.run(job, dry=True)
    after_dry = await shop.source()

    await shop.subject.run(job)
    synced = await shop.source()
    shop.snapshots.failure = "git_auth_failed"
    await shop.subject.run(job)
    failed = await shop.source()

    assert counts(dry)["would_sync"] == SHOP
    assert (after_dry.remote_commit, after_dry.last_checked_at) == (None, None)
    assert (synced.remote_commit, synced.last_check_code) == (COMMIT_B, None)
    assert synced.last_checked_at is not None
    assert (failed.remote_commit, failed.last_check_code) == (COMMIT_B, "git_auth_failed")


async def test_a_pattern_syncs_the_git_backed_matches_and_skips_the_rest(shop: Shop) -> None:
    await shop.seed(PLAIN)
    await shop.seed("zeta")
    _, job = await shop.subject.rule(pattern("sh*", "pl*"))

    result = await shop.subject.run(job)

    detail = counts(result)
    assert result.outcome == "success"
    assert (detail["matched"], detail["synced"], detail["not_git_backed"]) == (2, 1, 1)
    assert set(detail["target_outcomes"].split(", ")) == {
        f"{PLAIN}: skipped (not_git_backed)",
        f"{SHOP}: done",
    }
    assert [row["target_id"] for row in shop.rows()] == [SHOP]


async def test_a_pattern_that_matches_no_stack_ends_skipped_no_match(shop: Shop) -> None:
    _, job = await shop.subject.rule(pattern("zz*"))

    result = await shop.subject.run(job)

    assert (result.outcome, result.reason) == ("skipped", "no_match")
    assert counts(result)["matched"] == 0
    assert shop.snapshots.calls == []


async def test_a_named_stack_that_does_not_exist_fails_the_run_as_missing(shop: Shop) -> None:
    _, job = await shop.subject.rule(selector("ghost"))

    result = await shop.subject.run(job)

    assert (result.outcome, result.reason) == ("failure", "target_missing")
    assert shop.snapshots.calls == []


async def test_a_webhook_sync_redeploys_as_the_receiver_and_skips_plain_and_pinned_stacks(
    shop: Shop,
) -> None:
    await shop.seed(PLAIN)
    await shop.seed(PINNED, source=fields("commit", PIN))
    shop.webhook()
    rule_id, job = await shop.subject.rule(
        selector(SHOP, PLAIN, PINNED), {"action": "sync"}, name="Sync shop"
    )
    await shop.arm_webhook(rule_id)

    result = await shop.subject.run(job, trigger="webhook")

    detail = counts(result)
    [row] = shop.rows()
    assert result.outcome == "success"
    assert (detail["calls"], detail["caller_address"]) == (PENDING_CALLS, CALLER_ADDRESS)
    assert (detail["synced"], detail["not_git_backed"], detail["commit_pinned"]) == (1, 1, 1)
    assert (row["actor_type"], row["actor_subsystem"], row["rule_id"]) == (
        "subsystem",
        RECEIVER,
        rule_id,
    )
    assert detail_of(row)["trigger"] == "git"
    assert verbs(shop.snapshots) == ["resolve", "take"]
    assert (await shop.source()).deployed_commit == COMMIT_B


async def test_a_webhook_sync_whose_target_is_no_longer_a_stack_selector_fails_the_run(
    shop: Shop,
) -> None:
    shop.webhook()
    rule_id, job = await shop.subject.rule(
        {"kind": "container", "names": ["web"]}, {"action": "sync"}
    )
    await shop.arm_webhook(rule_id)

    result = await shop.subject.run(job, trigger="webhook")

    assert (result.outcome, result.reason) == ("failure", "selector_invalid")
    assert shop.snapshots.calls == []


def test_the_syncer_declares_the_policies_the_scheduler_runs_it_under() -> None:
    syncer = StackGitSyncer

    assert syncer.name == NAME
    assert syncer.target_kinds == frozenset({"stack", "stack_pattern"})
    assert syncer.stack_kinds == frozenset({"compose"})
    assert (syncer.min_interval_seconds, syncer.overrun_policy) == (300, "skip")
    assert (syncer.supports_dry_run, syncer.requires_environment) == (True, True)
    assert (syncer.failure_threshold, syncer.max_concurrent_runs) == (5, 2)
    assert syncer.run_timeout.total_seconds() == 30 * 60
    assert syncer.suppression_window.total_seconds() == 5 * 60
    assert syncer.allowed_overrun_policies == frozenset({"skip"})


def source_row(*, token: bool = False) -> StoredStackGitSource:
    now = "2026-01-01T00:00:00Z"
    return StoredStackGitSource(
        id=1,
        owner_id=1,
        repository_url=REPOSITORY,
        ref_kind="branch",
        ref="main",
        compose_path=COMPOSE_PATH,
        username=USERNAME,
        secret_kind="static" if token else "none",
        secret_ciphertext=None,
        derived_secret_ciphertext=None,
        derived_secret_expires_at=None,
        derived_secret_refreshed_at=None,
        stored_commit=None,
        last_checked_at=None,
        last_check_code=None,
        created_at=now,
        updated_at=now,
        remote_commit=None,
        deployed_commit=None,
    )


class RejectingSnapshots(FakeGitSnapshots):
    async def take(self, spec: GitSourceSpec, *, user_id: int, compose_path: str) -> Snapshot:
        raise ComposeDocumentRejected({"compose_file": "refused"}, "invalid_compose")


async def test_the_fetcher_hands_the_client_the_source_and_the_token_with_its_username() -> None:
    fake = FakeGitSnapshots(Snapshot(COMMIT_B, "services: {}\n"), resolved=COMMIT_B)
    fetcher = StackGitFetcher(snapshots=cast(GitSnapshots, fake))

    commit = await fetcher.resolve(source_row(token=True), TOKEN, user_id=7)
    snapshot = await fetcher.take(source_row(), None, user_id=7)

    [(_, with_token, user, _), (_, without, _, path)] = fake.calls
    assert (commit, snapshot.commit, user, path) == (COMMIT_B, COMMIT_B, 7, COMPOSE_PATH)
    assert (with_token.url, with_token.ref_kind, with_token.ref) == (REPOSITORY, "branch", "main")
    assert (with_token.token, with_token.username) == (TOKEN, USERNAME)
    assert (without.token, without.username) == (None, None)


@pytest.mark.parametrize("operation", ["resolve", "take"])
async def test_the_fetcher_states_a_git_failure_as_its_code(operation: str) -> None:
    fake = FakeGitSnapshots(Snapshot(COMMIT_B, ""), failure="git_ref_not_found")
    fetcher = StackGitFetcher(snapshots=cast(GitSnapshots, fake))

    with pytest.raises(SourceUnavailable) as refused:
        await getattr(fetcher, operation)(source_row(), None, user_id=1)

    assert refused.value.reason == "git_ref_not_found"


async def test_the_fetcher_states_refused_content_as_the_documents_reason() -> None:
    fake = RejectingSnapshots(Snapshot(COMMIT_B, ""))
    fetcher = StackGitFetcher(snapshots=cast(GitSnapshots, fake))

    with pytest.raises(SourceUnavailable) as refused:
        await fetcher.take(source_row(), None, user_id=1)

    assert refused.value.reason == "invalid_compose"


async def test_a_host_with_no_trust_store_fails_the_fetch_as_git_tls_not_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable() -> ssl.SSLContext:
        raise SystemTrustUnavailable("none")

    monkeypatch.setattr("app.services.git_sync.system_trust_context", unavailable)
    fetcher = StackGitFetcher()

    with pytest.raises(SourceUnavailable) as refused:
        await fetcher.resolve(source_row(), None, user_id=1)

    assert refused.value.reason == "git_tls"


async def test_a_run_over_three_unchanged_stacks_lists_the_host_once(shop: Shop) -> None:
    shop.snapshots.resolved = COMMIT_A
    for number, name in enumerate(("shop-blog", "shop-wiki"), start=3):
        stack_id = await shop.seed(name, source=fields())
        await shop.sources().record_store(stack_id, commit=COMMIT_A)
        await shop.sources().record_deploy(stack_id, commit=COMMIT_A)
        project_box(shop.subject.host, number, name, "web", state="running")
    _, job = await shop.subject.rule(pattern("shop*"))
    before = len(shop.subject.host.calls("GET", "/containers/json"))

    result = await shop.subject.run(job)

    assert counts(result)["unchanged"] == 3
    assert len(shop.subject.host.calls("GET", "/containers/json")) - before == 1
