"""Custom templates: who sees and changes them, what a save refuses, what is audited and used."""

import inspect
import json
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Database
from app.db.repositories.custom_template import MAX_PER_OWNER, TemplateVariable
from app.db.repositories.stack import StoredVariable
from app.services.activity import ActivityRecorder
from app.services.app_template import (
    CustomTemplateRef,
    parse_custom_template_ref,
    parse_template_ref,
    template_ref,
)
from app.services.custom_templates import (
    CustomTemplateService,
    RepositoryStackDrafts,
    StackDraftInput,
    TemplateRejected,
)
from app.services.stack_document import VariableInput
from tests.job_support import ADMIN, STANDARD
from tests.scheduler.support import Clock

OTHER = Principal(user_id=3, username="other-user", role="standard")
COMPOSE = "services:\n  web:\n    image: nginx:1.27\n"
GIT_COMPOSE = "services:\n  api:\n    image: busybox:1.37\n"
STEP = 5
ENVIRONMENT_ID = 1


def variable(name: str, value: str | None = "", *, secret: bool = False, row: int = 0) -> Any:
    return VariableInput(name, value, secret, False, row)


class Rig:
    """The service over a throwaway database, one session per call as a request would open."""

    def __init__(self, database: Database, drafts: Any = None) -> None:
        self.database = database
        self.clock = Clock()
        self.drafts = drafts

    async def call(self, name: str, *arguments: Any, **options: Any) -> Any:
        async with self.database.session() as session:
            service = CustomTemplateService(
                session,
                self.clock,
                ActivityRecorder(session, self.clock),
                drafts=self.drafts,
            )
            return await getattr(service, name)(*arguments, **options)

    async def outcome(self, name: str, *arguments: Any, **options: Any) -> Any:
        try:
            await self.call(name, *arguments, **options)
        except TemplateRejected as refused:
            return refused.reason
        except ValidationFailed as refused:
            return refused.fields
        except PermissionDenied:
            return "denied"
        except ResourceNotFound:
            return "notfound"
        return "ok"

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
        connection = self.database.connect()
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def events(self, action: str) -> list[dict[str, Any]]:
        return [
            {**dict(row), "detail": json.loads(row["detail"]) if row["detail"] else {}}
            for row in self.rows(
                "SELECT result, target_type, target_id, environment_id, detail "
                "FROM activity_event WHERE action = ? ORDER BY id",
                (action,),
            )
        ]

    async def made(self, actor: Principal = STANDARD, **changes: Any) -> int:
        self.clock.jump(STEP)
        values: dict[str, Any] = {
            "title": "Web",
            "description": "",
            "kind": "compose",
            "compose_file": COMPOSE,
            "variables": [],
        }
        found = await self.call("create", actor, **(values | changes))
        assert isinstance(found, int)
        return found

    def write(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        connection = self.database.connect()
        try:
            connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def make_git(self, template_id: int) -> None:
        self.write(
            "INSERT INTO custom_template_git_source (template_id, repository_url, ref_kind, "
            "ref_name, compose_path, secret_kind, created_at, updated_at) "
            "VALUES (?, 'https://git.example.test/a/b', 'branch', 'main', 'compose.yaml', "
            "'none', 't', 't')",
            (template_id,),
        )

    def fill(self, owner_id: int, count: int) -> None:
        self.write(
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?) "
            "INSERT INTO custom_template (title, kind, compose_file, owner_user_id, created_at, "
            "updated_at) SELECT 'filler', 'compose', 'services: {}', ?, 't', 't' FROM n",
            (count, owner_id),
        )

    def stamp(self, template_id: int) -> str:
        [row] = self.rows("SELECT updated_at FROM custom_template WHERE id = ?", (template_id,))
        return str(row["updated_at"])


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


async def test_an_unshared_template_is_seen_by_its_owner_and_administrators_only(
    rig: Rig,
) -> None:
    template_id = await rig.made(STANDARD)

    seen = {
        who.username: await rig.outcome("get", who, template_id) for who in (STANDARD, OTHER, ADMIN)
    }
    listed = {
        who.username: [each.id for each in (await rig.call("page", who)).items]
        for who in (STANDARD, OTHER, ADMIN)
    }

    assert seen == {"standard-user": "ok", "other-user": "notfound", "admin-user": "ok"}
    assert listed == {
        "standard-user": [template_id],
        "other-user": [],
        "admin-user": [template_id],
    }


async def test_a_shared_template_is_read_only_to_another_user_and_editable_by_an_administrator(
    rig: Rig,
) -> None:
    template_id = await rig.made(STANDARD)
    await rig.call("set_shared", ADMIN, template_id, shared=True)
    stamp = rig.stamp(template_id)
    change = {
        "title": "New",
        "description": "",
        "compose_file": COMPOSE,
        "variables": [],
        "expected_updated_at": stamp,
    }

    view = await rig.call("get", OTHER, template_id)
    refused = await rig.outcome("update", OTHER, template_id, **change)
    refused_delete = await rig.outcome("delete", OTHER, template_id, expected_title="Web")
    by_admin = await rig.outcome("update", ADMIN, template_id, **change)

    assert (view.shared, view.can_edit, view.is_owner, view.can_share) == (
        True,
        False,
        False,
        False,
    )
    assert (refused, refused_delete, by_admin) == ("denied", "denied", "ok")
    assert rig.events("custom_template_updated")[0]["result"] == "success"


async def test_only_an_administrator_shares_and_an_owner_cannot_share_their_own(rig: Rig) -> None:
    template_id = await rig.made(STANDARD)

    owner = await rig.outcome("set_shared", STANDARD, template_id, shared=True)
    stranger = await rig.outcome("set_shared", OTHER, template_id, shared=True)
    await rig.call("set_shared", ADMIN, template_id, shared=True)
    await rig.call("set_shared", ADMIN, template_id, shared=True)
    await rig.call("set_shared", ADMIN, template_id, shared=False)

    assert (owner, stranger) == ("denied", "notfound")
    shares = rig.events("custom_template_shared")
    assert [row["detail"]["shared"] for row in shares] == [True, False]


async def test_the_four_rows_carry_their_detail_and_no_environment(rig: Rig) -> None:
    template_id = await rig.made(
        STANDARD,
        title="Stack",
        variables=[variable("TAG", "1.0", row=0), variable("TOKEN", None, secret=True, row=1)],
        from_stack=True,
    )
    await rig.call(
        "update",
        STANDARD,
        template_id,
        title="Stack two",
        description="d",
        compose_file=COMPOSE,
        variables=[],
        expected_updated_at=rig.stamp(template_id),
    )
    await rig.call("set_shared", ADMIN, template_id, shared=True)
    await rig.call("delete", STANDARD, template_id, expected_title="Stack two")

    [created] = rig.events("custom_template_created")
    [updated] = rig.events("custom_template_updated")
    [shared] = rig.events("custom_template_shared")
    [deleted] = rig.events("custom_template_deleted")
    digest = created["detail"]["compose_digest"]
    assert len(digest) == 64 and updated["detail"]["compose_digest"] == digest
    assert created["detail"] == {
        "title": "Stack",
        "kind": "compose",
        "compose_digest": digest,
        "variables": 2,
        "source": "local",
        "from_stack": True,
    }
    assert updated["detail"]["title"] == "Stack two" and updated["detail"]["variables"] == 0
    assert shared["detail"]["shared"] is True
    assert deleted["detail"]["source"] == "local"
    for row in (created, updated, shared, deleted):
        assert (row["result"], row["target_type"], row["target_id"], row["environment_id"]) == (
            "success",
            "custom_template",
            str(template_id),
            None,
        )


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"compose_file": "services:\n  web:\n    build: .\n"}, "refused_construct"),
        pytest.param({"compose_file": "   "}, "invalid"),
        pytest.param({"title": " "}, "invalid"),
        pytest.param({"title": "x" * 129}, "invalid"),
        pytest.param({"description": "x" * 2001}, "invalid"),
        pytest.param({"kind": "container"}, "invalid"),
        pytest.param({"variables": [variable("PATH", "x")]}, "invalid"),
        pytest.param({"variables": [variable("A", "1"), variable("A", "2", row=1)]}, "invalid"),
        pytest.param({"variables": [variable("K", "x" * 8193)]}, "invalid"),
        pytest.param({"variables": [variable("K", "secret", secret=True)]}, "invalid"),
    ],
)
async def test_a_save_refuses_input_that_breaks_the_rules_and_audits_the_reason(
    rig: Rig, changes: dict[str, Any], reason: str
) -> None:
    values = {
        "title": "Web",
        "description": "",
        "kind": "compose",
        "compose_file": COMPOSE,
        "variables": [],
    }

    outcome = await rig.outcome("create", STANDARD, **(values | changes))

    assert outcome == reason
    assert rig.rows("SELECT id FROM custom_template") == []
    [failed] = rig.events("custom_template_created")
    assert (failed["result"], failed["detail"]["reason"]) == ("failure", reason)


async def test_variables_over_the_total_limit_are_refused(rig: Rig) -> None:
    rows = [variable(f"V{index}", "x" * 8000, row=index) for index in range(9)]

    outcome = await rig.outcome(
        "create",
        STANDARD,
        title="Big",
        description="",
        kind="compose",
        compose_file=COMPOSE,
        variables=rows,
    )

    assert outcome == "invalid"


async def test_a_swarm_template_is_checked_as_a_swarm_file(rig: Rig) -> None:
    swarm = "services:\n  web:\n    image: nginx:1.27\nsecrets:\n  s:\n    external: true\n"

    as_swarm = await rig.outcome(
        "create",
        STANDARD,
        title="S",
        description="",
        kind="swarm",
        compose_file=swarm,
        variables=[],
    )
    as_compose = await rig.outcome(
        "create",
        STANDARD,
        title="C",
        description="",
        kind="compose",
        compose_file=swarm,
        variables=[],
    )

    assert (as_swarm, as_compose) == ("ok", "refused_construct")


async def test_the_owner_cap_refuses_a_new_template_as_too_many_for_that_owner_only(
    rig: Rig,
) -> None:
    rig.fill(STANDARD.user_id, MAX_PER_OWNER)

    owner_capped = await rig.outcome(
        "create",
        STANDARD,
        title="x",
        description="",
        kind="compose",
        compose_file=COMPOSE,
        variables=[],
    )
    other_may = await rig.outcome(
        "create",
        OTHER,
        title="x",
        description="",
        kind="compose",
        compose_file=COMPOSE,
        variables=[],
    )

    assert (owner_capped, other_may) == ("too_many", "ok")
    [failed] = [row for row in rig.events("custom_template_created") if row["result"] == "failure"]
    assert failed["detail"]["reason"] == "too_many"


async def test_an_edit_bound_to_a_stale_stamp_is_refused_and_a_no_op_writes_no_row(
    rig: Rig,
) -> None:
    template_id = await rig.made(STANDARD)
    stamp = rig.stamp(template_id)
    same = {
        "title": "Web",
        "description": "",
        "compose_file": COMPOSE,
        "variables": [],
    }

    unchanged = await rig.call("update", STANDARD, template_id, **same, expected_updated_at=stamp)
    rig.clock.jump(STEP)
    await rig.call(
        "update", STANDARD, template_id, **(same | {"title": "Two"}), expected_updated_at=stamp
    )
    stale = await rig.outcome(
        "update", STANDARD, template_id, **(same | {"title": "Three"}), expected_updated_at=stamp
    )

    assert unchanged is False
    assert stale == "changed_since_review"
    assert len(rig.events("custom_template_updated")) == 2


async def test_a_git_template_refuses_a_changed_compose_file_and_keeps_its_other_edits(
    rig: Rig,
) -> None:
    template_id = await rig.made(STANDARD, compose_file=GIT_COMPOSE)
    rig.make_git(template_id)
    edit = {
        "title": "Renamed",
        "description": "",
        "compose_file": GIT_COMPOSE,
        "variables": [variable("TAG", "1")],
        "expected_updated_at": rig.stamp(template_id),
    }

    refused = await rig.outcome(
        "update", STANDARD, template_id, **(edit | {"compose_file": COMPOSE})
    )
    allowed = await rig.outcome("update", STANDARD, template_id, **edit)
    view = await rig.call("get", STANDARD, template_id)

    assert (refused, allowed) == ("git_managed", "ok")
    assert (view.is_git, view.title, view.compose_file) == (True, "Renamed", GIT_COMPOSE)
    failed = [row for row in rig.events("custom_template_updated") if row["result"] == "failure"]
    assert failed[0]["detail"]["reason"] == "git_managed"


async def test_a_deletion_is_bound_to_the_reviewed_title_byte_for_byte(rig: Rig) -> None:
    template_id = await rig.made(STANDARD, title="Web")

    wrong_case = await rig.outcome("delete", STANDARD, template_id, expected_title="web")
    await rig.call("delete", STANDARD, template_id, expected_title="Web")
    gone = await rig.outcome("delete", STANDARD, template_id, expected_title="Web")

    assert (wrong_case, gone) == ("changed_since_review", "notfound")
    assert rig.rows("SELECT id FROM custom_template") == []
    assert [row["result"] for row in rig.events("custom_template_deleted")] == [
        "failure",
        "success",
    ]


async def test_deleting_a_git_template_records_its_source_and_removes_the_source_row(
    rig: Rig,
) -> None:
    template_id = await rig.made(STANDARD)
    rig.make_git(template_id)

    await rig.call("delete", STANDARD, template_id, expected_title="Web")

    assert rig.events("custom_template_deleted")[0]["detail"]["source"] == "git"
    assert rig.rows("SELECT id FROM custom_template_git_source") == []


async def test_the_list_filters_by_text_and_kind_and_pages_by_offset(rig: Rig) -> None:
    await rig.made(STANDARD, title="Alpha web")
    await rig.made(STANDARD, title="Beta db")
    await rig.made(
        STANDARD,
        title="Gamma",
        kind="swarm",
        compose_file="services:\n  web:\n    image: nginx:1.27\n",
    )

    first = await rig.call("page", STANDARD, limit=2)
    rest = await rig.call("page", STANDARD, limit=2, cursor=first.next_cursor)
    found = await rig.call("page", STANDARD, q="WEB")
    swarm = await rig.call("page", STANDARD, kind="swarm")

    assert [each.title for each in first.items] == ["Alpha web", "Beta db"]
    assert [each.title for each in rest.items] == ["Gamma"] and rest.next_cursor is None
    assert [each.title for each in found.items] == ["Alpha web"]
    assert [each.title for each in swarm.items] == ["Gamma"]
    assert await rig.outcome("page", STANDARD, cursor="-1") == {
        "cursor": "The page cursor is not valid."
    }


async def test_a_template_is_used_through_its_reference_only_where_the_viewer_may_see_it(
    rig: Rig,
) -> None:
    template_id = await rig.made(
        STANDARD,
        compose_file="services:\n  web:\n    image: ${IMAGE:-nginx}\n",
        variables=[variable("IMAGE", "nginx", row=0), variable("TOKEN", None, secret=True, row=1)],
    )
    reference = f"custom:{template_id}"

    own = await rig.call("get_for_use", STANDARD, reference)
    hidden = await rig.call("get_for_use", OTHER, reference)
    await rig.call("set_shared", ADMIN, template_id, shared=True)
    shared = await rig.call("get_for_use", OTHER, reference)
    unknown = await rig.call("get_for_use", STANDARD, "custom:999")
    catalogue = await rig.call("get_for_use", STANDARD, "1:nginx")

    assert own is not None and "${IMAGE:-nginx}" in own.compose_file
    assert own.variables == (
        TemplateVariable("IMAGE", "nginx", False),
        TemplateVariable("TOKEN", None, True),
    )
    assert (hidden, unknown, catalogue) == (None, None, None)
    assert shared == own


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("custom:7", CustomTemplateRef(7), id="plain"),
        pytest.param("custom:0", None, id="zero"),
        pytest.param("custom:07", None, id="leading-zero"),
        pytest.param("custom:", None, id="empty"),
        pytest.param("custom:x", None, id="non-numeric"),
        pytest.param("custom:1:plex", None, id="catalogue-shaped"),
        pytest.param("Custom:1", None, id="case"),
        pytest.param("3:custom", None, id="reversed"),
        pytest.param("custom:" + "9" * 30, None, id="out-of-range"),
    ],
)
def test_a_custom_reference_parses_only_in_its_exact_form(
    text: str, expected: CustomTemplateRef | None
) -> None:
    assert parse_custom_template_ref(text) == expected


def test_a_custom_reference_never_parses_as_a_catalogue_reference_and_back() -> None:
    assert parse_template_ref(CustomTemplateRef(5).text) is None
    assert parse_custom_template_ref(template_ref(5, "nginx")) is None
    assert parse_custom_template_ref(CustomTemplateRef(5).text) == CustomTemplateRef(5)


class FakeDrafts:
    def __init__(self, stack: StackDraftInput) -> None:
        self.stack = stack
        self.requests: list[tuple[int, str, str]] = []

    async def read(
        self, actor: Principal, environment_id: int, name: str, kind: str
    ) -> StackDraftInput:
        self.requests.append((environment_id, name, kind))
        if name != "shop":
            raise ResourceNotFound("not found")
        return self.stack


def test_the_fake_stack_reader_has_the_real_readers_public_surface() -> None:
    fake = {n: inspect.signature(f) for n, f in inspect.getmembers(FakeDrafts, inspect.isfunction)}
    real = {
        n: inspect.signature(f)
        for n, f in inspect.getmembers(RepositoryStackDrafts, inspect.isfunction)
        if not n.startswith("_")
    }

    assert list(real) == ["read"]
    assert list(real["read"].parameters) == list(fake["read"].parameters)
    assert {n for n in fake if not n.startswith("_")} == set(real)


async def test_a_draft_from_a_stack_carries_defaults_and_secret_names_and_stores_nothing(
    rig: Rig,
) -> None:
    stack = StackDraftInput(
        COMPOSE,
        (
            StoredVariable(1, "TAG", False, "1.0"),
            StoredVariable(2, "EMPTY", False, None),
            StoredVariable(3, "TOKEN", True, None),
        ),
    )
    rig.drafts = FakeDrafts(stack)

    draft = await rig.call("draft_from_stack", STANDARD, ENVIRONMENT_ID, "shop", "compose")
    unreadable = await rig.outcome(
        "draft_from_stack", STANDARD, ENVIRONMENT_ID, "hidden", "compose"
    )

    assert (draft.title, draft.kind, draft.compose_file) == ("shop", "compose", COMPOSE)
    assert draft.variables == (
        TemplateVariable("TAG", "1.0", False),
        TemplateVariable("EMPTY", "", False),
        TemplateVariable("TOKEN", None, True),
    )
    assert unreadable == "notfound"
    assert rig.rows("SELECT id FROM custom_template") == []
    assert rig.events("custom_template_created") == []


async def test_a_draft_without_a_stack_reader_is_not_found(rig: Rig) -> None:
    assert (
        await rig.outcome("draft_from_stack", STANDARD, ENVIRONMENT_ID, "shop", "compose")
        == "notfound"
    )
