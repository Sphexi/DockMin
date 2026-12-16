"""The custom template pages: list, forms, sharing, Git sources and what each role may see."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html import unescape
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response

from app.auth.principal import Principal
from app.git_remote.errors import GitCode
from app.services.activity import ActivityRecorder
from app.services.custom_template_git import CustomTemplateGitService
from app.services.custom_templates import CustomTemplateService
from app.services.git_snapshot import GitSnapshots
from app.services.git_source import GIT_MESSAGES, GitSourceForm, Snapshot
from app.services.stack_document import VariableInput
from app.web import template_forms, template_routes
from app.wiring.providers import instance as instance_providers
from tests.auth_support import csrf_form
from tests.git_support import FakeGitSnapshots
from tests.job_support import ADMIN, STANDARD
from tests.stack_support import (  # noqa: F401
    job_id_of,
    settle_stack_job,
    stopped_stack_jobs,
    variable_fields,
)
from tests.web.environment_support import World
from tests.web.flash_support import landed_texts, location
from tests.web.helpers import checked_values, form_values, inline_code_in, value_of
from tests.web.registry_support import visible_text

OK, SEE_OTHER, FORBIDDEN, NOT_FOUND = 200, 303, 403, 404
UNPROCESSABLE, UNAVAILABLE = 422, 503
HTMX = {"HX-Request": "true"}
LIST = "/templates/-/custom"
TOKEN = "repository-token-sentinel"
REPOSITORY = "https://git.example.test/team/app.git"
OTHER_HOST = "https://other.example.test/team/app.git"
PATH = "deploy/compose.yaml"
FIRST_COMMIT = "a" * 40
SECOND_COMMIT = "b" * 40
FIRST = "services:\n  api:\n    image: busybox:1.37\n"
SECOND = "services:\n  api:\n    image: busybox:1.38\n"
COMPOSE = "services:\n  web:\n    image: nginx:1\n    environment:\n      - MODE=${MODE}\n"
REFUSED = "x-base: &base {restart: always}\nservices:\n  web:\n    <<: *base\n    image: nginx:1\n"
HOSTILE = "<script>alert(1)</script>"
STALE_STAMP = "2000-01-01T00:00:00.000Z"


@dataclass
class GitRig:
    """The snapshot service the Git routes use, replaced by a fake that records its calls."""

    snapshots: FakeGitSnapshots
    built: list[object] = field(default_factory=list)

    def serve(self, commit: str, text: str) -> None:
        self.snapshots.snapshot = Snapshot(commit=commit, compose_text=text)

    def fail_with(self, code: GitCode | None) -> None:
        self.snapshots.failure = code


@pytest.fixture
def git(monkeypatch: pytest.MonkeyPatch) -> GitRig:
    rig = GitRig(FakeGitSnapshots(Snapshot(commit=FIRST_COMMIT, compose_text=FIRST)))

    def builder(
        db: Any, runtime: Any, vault: Any, activity: Any, slots: Any, trust: Any = None
    ) -> CustomTemplateGitService:
        rig.built.append(slots)
        return CustomTemplateGitService(
            db, vault, runtime.clock, activity, cast(GitSnapshots, rig.snapshots)
        )

    monkeypatch.setattr(instance_providers, "build_custom_template_git", builder)
    return rig


def variable(name: str, value: str | None = "", *, secret: bool = False, row: int = 0) -> Any:
    return VariableInput(name, None if secret else value, secret, False, row)


async def seed(
    app: FastAPI,
    owner: Principal,
    title: str,
    *,
    text: str = COMPOSE,
    kind: str = "compose",
    shared: bool = False,
    variables: tuple[Any, ...] = (variable("MODE", "fast"),),
) -> int:
    clock = app.state.runtime.auth.clock
    async with app.state.runtime.database.session() as db:
        service = CustomTemplateService(db, clock, ActivityRecorder(db, clock))
        template_id: int = await service.create(
            owner,
            title=title,
            description="",
            kind=kind,  # type: ignore[arg-type]
            compose_file=text,
            variables=variables,
        )
        if shared:
            await service.set_shared(ADMIN, template_id, shared=True)
    return template_id


async def seed_git(
    app: FastAPI, rig: GitRig, owner: Principal, title: str, *, shared: bool = False
) -> int:
    clock = app.state.runtime.auth.clock
    async with app.state.runtime.database.session() as db:
        service = CustomTemplateGitService(
            db,
            app.state.runtime.vault,
            clock,
            ActivityRecorder(db, clock),
            cast(GitSnapshots, rig.snapshots),
        )
        template_id: int = await service.create_from_git(
            owner,
            title=title,
            description="",
            kind="compose",
            form=GitSourceForm.parse(
                repository_url=REPOSITORY,
                ref_kind="branch",
                ref="main",
                compose_path=PATH,
                username="reader",
                token=TOKEN,
            ),
            variables=(),
        )
        if shared:
            await CustomTemplateService(db, clock, ActivityRecorder(db, clock)).set_shared(
                ADMIN, template_id, shared=True
            )
    rig.snapshots.calls.clear()
    return template_id


async def events(app: FastAPI, action: str) -> list[dict[str, Any]]:
    async with app.state.runtime.database.session() as db:
        rows = await db.fetch_limited(
            "SELECT detail FROM activity_event WHERE action = ? AND result = 'success'",
            (action,),
            limit=20,
        )
    return [{"detail": json.loads(row["detail"] or "{}")} for row in rows]


async def scalar(app: FastAPI, sql: str, params: tuple[Any, ...] = ()) -> Any:
    async with app.state.runtime.database.session() as db:
        rows = await db.fetch_limited(sql, params, limit=1)
    return rows[0][0] if rows else None


def text_of(response: Response) -> str:
    return " ".join(unescape(visible_text(response.text)).split())


def titles_in(response: Response) -> list[str]:
    return re.findall(
        r'<th scope="row">\s*<a href="/templates/-/custom/\d+/edit">([^<]+)</a>', response.text
    )


def local_form(html: str) -> str:
    """Return the markup of the page before its repository form."""
    return html.split('aria-labelledby="git-heading"')[0]


def ids_in(response: Response) -> list[str]:
    return re.findall(
        r'\bid="([^"_]+)"', re.sub(r"<template.*?</template>", "", response.text, flags=re.S)
    )


def edit_path(template_id: int) -> str:
    return f"{LIST}/{template_id}/edit"


async def post(client: AsyncClient, path: str, **fields: str) -> Response:
    return await client.post(path, data=csrf_form(client, **fields))


async def test_the_list_shows_what_each_role_may_see_and_narrows_by_search_and_kind(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    app = world.app
    await seed(app, ADMIN, "Admin private")
    await seed(app, ADMIN, "Shared stack", shared=True)
    await seed(app, STANDARD, "Standard swarm", kind="swarm", text=COMPOSE)
    await seed_git(app, git, STANDARD, "Repo template")

    admin = await admin_client.get(LIST)
    standard = await standard_client.get(LIST)
    searched = await standard_client.get(f"{LIST}?q=swarm")
    by_kind = await standard_client.get(f"{LIST}?kind=swarm")
    table = await standard_client.get(f"{LIST}?limit=1", headers=HTMX)
    paged = await standard_client.get(f"{LIST}?limit=1")
    later = await standard_client.get(
        re.findall(r'href="([^"]*cursor=[^"]+)"', paged.text)[0].replace("&amp;", "&")
    )

    assert titles_in(admin) == ["Admin private", "Repo template", "Shared stack", "Standard swarm"]
    assert titles_in(standard) == ["Repo template", "Shared stack", "Standard swarm"]
    assert titles_in(searched) == titles_in(by_kind) == ["Standard swarm"]
    assert "From a repository" in standard.text
    assert 'id="custom-templates-table"' in table.text and "<html" not in table.text
    assert len(titles_in(paged)) == 1 and len(titles_in(later)) == 1
    assert titles_in(paged) != titles_in(later)
    assert (await standard_client.get(f"{LIST}?kind=bogus")).status_code == UNPROCESSABLE
    assert (await standard_client.get(f"{LIST}?cursor=zzz")).status_code == 400
    assert inline_code_in(standard.text) == []
    assert standard.headers["cache-control"] == "no-store"


async def test_a_template_is_created_edited_and_deleted_by_its_owner_with_each_change_recorded(
    standard_client: AsyncClient, world: World
) -> None:
    created = await post(
        standard_client,
        f"{LIST}/new",
        title="  Blog  ",
        description="A blog",
        kind="compose",
        compose_file=COMPOSE.replace("\n", "\r\n"),
        **variable_fields(("MODE", "fast", False), ("TOKEN", "", True)),
    )
    template_id = int(location(created).split("/")[-2])
    page = await standard_client.get(location(created))
    values = form_values(local_form(page.text))
    stale = values["expected_updated_at"]

    saved = await post(
        standard_client,
        edit_path(template_id),
        title="Blog two",
        description="A blog",
        expected_updated_at=stale,
        compose_file=COMPOSE,
        **variable_fields(("MODE", "slow", False)),
    )
    again = await post(
        standard_client,
        edit_path(template_id),
        title="Blog three",
        description="",
        expected_updated_at=STALE_STAMP,
        compose_file=COMPOSE,
    )
    more_rows = await post(
        standard_client,
        edit_path(template_id),
        title="Draft",
        expected_updated_at=STALE_STAMP,
        compose_file=COMPOSE,
        rows="variable",
        **variable_fields(("MODE", "slow", False)),
    )
    confirm = await standard_client.get(f"{LIST}/{template_id}/delete")
    wrong = await post(
        standard_client, f"{LIST}/{template_id}/delete", expected_title="Another title"
    )
    deleted = await post(standard_client, f"{LIST}/{template_id}/delete", expected_title="Blog two")

    assert (created.status_code, location(created)) == (SEE_OTHER, edit_path(template_id))
    assert values["title"] == "Blog" and values["variable-0-name"] == "MODE"
    assert [key for key in values if key.endswith("-secret")] == ["variable-1-secret"]
    assert saved.status_code == SEE_OTHER
    assert again.status_code == UNPROCESSABLE
    assert "Changed since it was reviewed" in text_of(again)
    assert value_of(again.text, "title") == "Blog two"
    assert more_rows.status_code == OK and value_of(more_rows.text, "title") == "Draft"
    assert "Blog two" in confirm.text and "Delete template" in confirm.text
    assert wrong.status_code == UNPROCESSABLE and "Changed since it was reviewed" in text_of(wrong)
    assert (deleted.status_code, location(deleted)) == (SEE_OTHER, LIST)
    assert (await standard_client.get(edit_path(template_id))).status_code == NOT_FOUND
    assert [e["detail"]["source"] for e in await events(world.app, "custom_template_created")] == [
        "local"
    ]
    assert len(await events(world.app, "custom_template_updated")) == 1
    assert len(await events(world.app, "custom_template_deleted")) == 1


async def test_a_refused_file_a_bad_row_and_a_hostile_title_are_shown_in_place_and_never_as_markup(
    standard_client: AsyncClient, world: World
) -> None:
    refused = await post(
        standard_client,
        f"{LIST}/new",
        title="Merge",
        kind="compose",
        compose_file=REFUSED,
    )
    bad_row = await post(
        standard_client,
        f"{LIST}/new",
        title="Rows",
        kind="compose",
        compose_file=COMPOSE,
        **variable_fields(("1BAD", "x", False)),
    )
    hostile = await post(
        standard_client, f"{LIST}/new", title=HOSTILE, kind="compose", compose_file=COMPOSE
    )
    shown = await standard_client.get(location(hostile))
    listing = await standard_client.get(LIST)
    more = await post(
        standard_client,
        f"{LIST}/new",
        title="Keep",
        kind="compose",
        compose_file=COMPOSE,
        rows="variable",
        **variable_fields(("MODE", "x", False)),
    )

    assert refused.status_code == UNPROCESSABLE and "field__error" in refused.text
    assert bad_row.status_code == UNPROCESSABLE and "starting with a letter" in bad_row.text
    assert value_of(bad_row.text, "variable-0-name") == "1BAD"
    assert hostile.status_code == SEE_OTHER
    assert HOSTILE not in shown.text and HOSTILE not in listing.text
    assert "&lt;script&gt;" in shown.text and "&lt;script&gt;" in listing.text
    assert more.status_code == OK and value_of(more.text, "title") == "Keep"
    assert len(form_values(more.text)) > len(form_values(refused.text))
    assert await scalar(world.app, "SELECT COUNT(*) FROM custom_template WHERE title = 'Keep'") == 0


async def test_another_user_sees_an_unshared_template_as_missing_and_a_shared_one_read_only(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World
) -> None:
    private = await seed(world.app, ADMIN, "Private")
    shared = await seed(world.app, ADMIN, "Shared", shared=True)

    hidden = await standard_client.get(edit_path(private))
    read_only = await standard_client.get(edit_path(shared))
    forbidden = await post(
        standard_client,
        edit_path(shared),
        title="Taken over",
        expected_updated_at="x",
        compose_file=COMPOSE,
    )
    cannot_share = await post(standard_client, f"{LIST}/{shared}/share", shared="no")
    cannot_delete = await standard_client.get(f"{LIST}/{shared}/delete")
    admin_view = await admin_client.get(edit_path(private))

    assert hidden.status_code == NOT_FOUND
    assert read_only.status_code == OK
    assert "Only its owner or an administrator can change it" in text_of(read_only)
    assert 'name="expected_updated_at"' not in read_only.text and "readonly" in read_only.text
    assert "Share with every user" not in read_only.text and "Stop sharing" not in read_only.text
    assert forbidden.status_code == cannot_share.status_code == FORBIDDEN
    assert cannot_delete.status_code == FORBIDDEN
    assert admin_view.status_code == OK and "Share with every user" in admin_view.text


async def test_an_administrator_shares_and_unshares_and_each_change_is_recorded(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World
) -> None:
    template_id = await seed(world.app, STANDARD, "Mine")

    before = await admin_client.get(edit_path(template_id))
    shared = await post(admin_client, f"{LIST}/{template_id}/share", shared="yes")
    visible = await standard_client.get(edit_path(template_id))
    unshared = await post(admin_client, f"{LIST}/{template_id}/share", shared="no")

    assert 'value="yes"' in before.text
    assert shared.status_code == unshared.status_code == SEE_OTHER
    assert visible.status_code == OK and "Stop sharing" not in visible.text
    assert [e["detail"]["shared"] for e in await events(world.app, "custom_template_shared")] == [
        True,
        False,
    ]


async def test_a_stack_page_link_opens_the_form_filled_from_the_stack_without_storing_anything(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World, stack_host: object
) -> None:
    created = await post(
        admin_client,
        f"/environments/{world.remote_id}/stacks/-/new",
        name="blog",
        compose_file=COMPOSE,
        **variable_fields(("MODE", "fast", False), ("TOKEN", "never-copied", True)),
    )
    await settle_stack_job(world.app, job_id_of(created))
    query = f"?environment_id={world.remote_id}&stack=blog&kind=compose"

    page = await admin_client.get(f"{LIST}/new{query}")
    missing = await admin_client.get(f"{LIST}/new?environment_id={world.remote_id}&stack=none")
    unseen = await standard_client.get(f"{LIST}/new{query}")

    values = form_values(local_form(page.text))
    assert page.status_code == OK
    assert values["title"] == "blog" and values["variable-0-value"] == "fast"
    assert "never-copied" not in page.text
    assert "Companion files are not copied" in text_of(page)
    assert "MODE=${MODE}" in unescape(page.text)
    assert missing.status_code == unseen.status_code == NOT_FOUND
    assert await scalar(world.app, "SELECT COUNT(*) FROM custom_template") == 0

    await post(
        admin_client,
        f"{LIST}/new",
        title="blog",
        kind="compose",
        compose_file=COMPOSE,
        from_stack="1",
    )
    assert [
        e["detail"]["from_stack"] for e in await events(world.app, "custom_template_created")
    ] == [True]


async def test_the_edit_page_offers_a_stack_form_only_where_the_template_kind_fits(
    admin_client: AsyncClient, world: World, swarm_host: object
) -> None:
    compose = await seed(world.app, ADMIN, "Compose one")
    swarm = await seed(world.app, ADMIN, "Swarm one", kind="swarm")

    compose_page = await admin_client.get(edit_path(compose))
    swarm_page = await admin_client.get(edit_path(swarm))

    def environments(response: Response) -> set[int]:
        found = re.findall(
            r'href="/environments/(\d+)/[a-z/-]*stacks/-/new\?template=([^"]+)"', response.text
        )
        return {int(identifier) for identifier, _ in found}

    assert environments(compose_page) == {world.local_id, world.down_id}
    assert environments(swarm_page) == {world.remote_id}
    assert f"template=custom%3A{compose}" in compose_page.text
    assert f"template=custom%3A{swarm}" in swarm_page.text


async def test_creating_from_a_repository_stores_the_text_and_the_source_and_shows_no_token(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    created = await post(
        standard_client,
        f"{LIST}/git/new",
        title="Repo",
        kind="compose",
        repository_url=REPOSITORY,
        ref_kind="branch",
        ref="main",
        compose_path=PATH,
        username="reader",
        token=TOKEN,
        **variable_fields(("MODE", "fast", False)),
    )
    page = await standard_client.get(location(created))
    listing = await standard_client.get(LIST)

    assert created.status_code == SEE_OTHER
    assert git.snapshots.calls[0][0] == "compose_only"
    assert all(each is world.app.state.runtime.git_fetch_slots for each in git.built) and git.built
    assert REPOSITORY in page.text and FIRST_COMMIT in page.text
    assert "cannot be edited here" in text_of(page) and "readonly" in page.text
    assert "Refresh from the repository" in page.text
    assert all(TOKEN not in each.text for each in (created, page, listing))
    assert [e["detail"]["source"] for e in await events(world.app, "custom_template_created")] == [
        "git"
    ]


async def test_a_refused_repository_form_is_shown_in_place_and_the_new_page_has_both_forms(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    git.fail_with("git_repository_not_found")
    missing = await post(
        standard_client,
        f"{LIST}/git/new",
        title="Repo",
        kind="compose",
        repository_url=REPOSITORY,
        ref_kind="branch",
        ref="main",
        compose_path=PATH,
        token=TOKEN,
    )
    invalid = await post(
        standard_client,
        f"{LIST}/git/new",
        title="Repo",
        kind="compose",
        repository_url="http://insecure.example.test/x.git",
        ref_kind="branch",
        ref="main",
        compose_path=PATH,
    )
    blank = await standard_client.get(f"{LIST}/new")

    ids = re.findall(r'\bid="([^"]+)"', blank.text)
    assert missing.status_code == invalid.status_code == UNPROCESSABLE
    assert "The repository was not found at that address." in text_of(missing)
    assert TOKEN not in missing.text and value_of(missing.text, "repository_url") == REPOSITORY
    assert "Use an address that starts with https://" in text_of(invalid)
    assert len(git.snapshots.calls) == 1
    assert len(ids) == len(set(ids))
    assert "From a repository" in blank.text and "Fetch and save template" in blank.text
    assert checked_values(blank.text, "ref_kind") == ["branch"]
    assert await scalar(world.app, "SELECT COUNT(*) FROM custom_template") == 0


async def test_opening_listing_and_sharing_a_git_template_never_reach_the_repository(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo", shared=True)

    owner = await standard_client.get(edit_path(template_id))
    listed = await standard_client.get(LIST)
    administrator = await admin_client.get(edit_path(template_id))
    other = await seed_git(world.app, git, ADMIN, "Admin repo", shared=True)
    viewer = await standard_client.get(edit_path(other))
    viewer_list = await standard_client.get(LIST)

    assert git.snapshots.calls == []
    assert "Refresh from the repository" in owner.text and REPOSITORY in owner.text
    assert "Refresh from the repository" in administrator.text
    assert "From a repository" in listed.text and "From a repository" in viewer_list.text
    assert "From a repository" in viewer.text and COMPOSE not in viewer.text
    assert FIRST.splitlines()[1] in unescape(viewer.text)
    assert all(
        needle not in viewer.text
        for needle in (
            REPOSITORY,
            "Refresh from the repository",
            "Edit source",
            "Detach",
            FIRST_COMMIT,
        )
    )


async def test_another_users_repository_actions_are_a_single_404_and_fetch_nothing(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, ADMIN, "Admin repo", shared=True)
    hidden = await seed_git(world.app, git, ADMIN, "Hidden repo")
    form = {
        "repository_url": REPOSITORY,
        "ref_kind": "branch",
        "ref": "main",
        "compose_path": PATH,
        "expected_updated_at": "x",
    }

    answers = [
        await post(standard_client, f"{LIST}/{template_id}/refresh", expected_commit=FIRST_COMMIT),
        await standard_client.get(f"{LIST}/{template_id}/git/source"),
        await post(standard_client, f"{LIST}/{template_id}/git/source", **form),
        await standard_client.get(f"{LIST}/{template_id}/git/detach"),
        await post(
            standard_client, f"{LIST}/{template_id}/git/detach", expected_title="Admin repo"
        ),
        await post(standard_client, f"{LIST}/{hidden}/refresh", expected_commit=FIRST_COMMIT),
    ]

    assert [each.status_code for each in answers] == [NOT_FOUND] * len(answers)
    assert git.snapshots.calls == []
    assert await scalar(world.app, "SELECT COUNT(*) FROM custom_template_git_source") == 2


async def test_refresh_stores_a_newer_commit_and_keeps_the_text_when_it_fails(
    standard_client: AsyncClient,
    world: World,
    git: GitRig,
    caplog: pytest.LogCaptureFixture,
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo")
    path = f"{LIST}/{template_id}/refresh"

    unchanged = await landed_texts(
        standard_client, await post(standard_client, path, expected_commit=FIRST_COMMIT)
    )
    git.serve(SECOND_COMMIT, SECOND)
    stale = await landed_texts(
        standard_client, await post(standard_client, path, expected_commit="c" * 40)
    )
    changed = await landed_texts(
        standard_client, await post(standard_client, path, expected_commit=FIRST_COMMIT)
    )
    after = await standard_client.get(edit_path(template_id))
    git.fail_with("git_auth_failed")
    failed = await landed_texts(
        standard_client, await post(standard_client, path, expected_commit=SECOND_COMMIT)
    )
    failure_page = await standard_client.get(edit_path(template_id))

    assert unchanged == [f"Already at {FIRST_COMMIT}"]
    assert stale == ["Changed since it was reviewed; nothing was saved."]
    assert changed == ["Compose file updated from the repository."]
    assert SECOND_COMMIT in after.text and "busybox:1.38" in unescape(after.text)
    assert failed == [GIT_MESSAGES["git_auth_failed"]]
    assert "The last refresh failed" in text_of(failure_page)
    assert "busybox:1.38" in unescape(failure_page.text)
    stored = [e["detail"] for e in await events(world.app, "custom_template_refreshed")]
    assert [row["commit_after"] for row in stored if "commit_after" in row] == [SECOND_COMMIT]
    assert TOKEN not in caplog.text and TOKEN not in failure_page.text


async def test_editing_the_source_saves_without_fetching_and_a_new_host_clears_the_token(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo")
    path = f"{LIST}/{template_id}/git/source"
    page = await standard_client.get(path)
    values = form_values(page.text)

    def source(**fields: str) -> dict[str, str]:
        return {"compose_path": PATH, "expected_updated_at": stamp, **fields}

    stamp = values["expected_updated_at"]
    notes = [
        await landed_texts(
            standard_client,
            await post(
                standard_client,
                path,
                **source(repository_url=REPOSITORY, ref_kind="tag", ref="v1"),
            ),
        )
    ]
    stamp = form_values((await standard_client.get(path)).text)["expected_updated_at"]
    notes.append(
        await landed_texts(
            standard_client,
            await post(
                standard_client,
                path,
                **source(repository_url=REPOSITORY, ref_kind="tag", ref="v1"),
            ),
        )
    )
    notes.append(
        await landed_texts(
            standard_client,
            await post(
                standard_client,
                path,
                **source(repository_url=OTHER_HOST, ref_kind="commit", ref="D" * 40),
            ),
        )
    )
    invalid = await post(
        standard_client,
        path,
        **source(repository_url=REPOSITORY, ref_kind="commit", ref="abc"),
    )
    final = await standard_client.get(edit_path(template_id))

    assert values["repository_url"] == REPOSITORY and values["token"] == ""
    assert TOKEN not in page.text and "A token is stored." in text_of(page)
    assert notes == [
        ["Source saved. The next refresh applies it."],
        ["Nothing changed."],
        [
            "Source saved. The next refresh applies it.",
            "The stored token was removed because the repository is on another host. "
            "Enter a new token to use one.",
        ],
    ]
    assert (
        invalid.status_code == UNPROCESSABLE
        and "Enter the full 40-character commit id" in text_of(invalid)
    )
    assert git.snapshots.calls == []
    assert OTHER_HOST in final.text and "None" in text_of(final)
    assert (
        await scalar(
            world.app, "SELECT COUNT(*) FROM custom_template_git_source WHERE secret_kind = 'none'"
        )
        == 1
    )


async def test_detaching_keeps_the_text_and_makes_it_editable(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo")
    path = f"{LIST}/{template_id}/git/detach"

    confirm = await standard_client.get(path)
    wrong = await post(standard_client, path, expected_title="Another")
    detached = await post(standard_client, path, expected_title="Repo")
    page = await standard_client.get(edit_path(template_id))

    assert "Detach repository" in confirm.text and "Repo" in confirm.text
    assert wrong.status_code == UNPROCESSABLE
    assert detached.status_code == SEE_OTHER
    assert "readonly" not in page.text and "Refresh from the repository" not in page.text
    assert "busybox:1.37" in unescape(page.text)
    assert (await standard_client.get(path)).status_code == NOT_FOUND
    assert len(await events(world.app, "custom_template_git_source_removed")) == 1


async def test_without_fetch_slots_the_repository_form_and_refresh_say_so_and_fetch_nothing(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo")
    slots = world.app.state.runtime.git_fetch_slots
    world.app.state.runtime.git_fetch_slots = None
    try:
        blank = await standard_client.get(f"{LIST}/new")
        create = await post(
            standard_client,
            f"{LIST}/git/new",
            title="Repo",
            kind="compose",
            repository_url=REPOSITORY,
            ref_kind="branch",
            ref="main",
            compose_path=PATH,
        )
        refreshed = await landed_texts(
            standard_client,
            await post(
                standard_client, f"{LIST}/{template_id}/refresh", expected_commit=FIRST_COMMIT
            ),
        )
        edit = await standard_client.get(edit_path(template_id))
        source = await standard_client.get(f"{LIST}/{template_id}/git/source")
    finally:
        world.app.state.runtime.git_fetch_slots = slots

    assert (
        "Git sources unavailable" in text_of(blank) and "Fetch and save template" not in blank.text
    )
    assert create.status_code == UNAVAILABLE and "Git sources unavailable" in text_of(create)
    assert refreshed == ["Git sources unavailable"]
    assert (
        "Git sources unavailable" in text_of(edit)
        and "Refresh from the repository" not in edit.text
    )
    assert source.status_code == UNAVAILABLE
    assert git.snapshots.calls == [] and git.built == []


async def test_a_custom_reference_on_the_container_form_reads_as_unavailable(
    standard_client: AsyncClient, world: World, container_host: object
) -> None:
    visible = await seed(world.app, STANDARD, "Mine")
    hidden = await seed(world.app, ADMIN, "Hidden")
    base = f"/environments/{world.remote_id}/containers/new?template="

    own = await standard_client.get(f"{base}custom:{visible}")
    other = await standard_client.get(f"{base}custom:{hidden}")
    unknown = await standard_client.get(f"{base}custom:9999")

    unavailable = "That template is not available to you, so the form is blank."
    assert [unavailable in each.text for each in (own, other, unknown)] == [True, True, True]


async def test_the_binding_carries_a_custom_template_only_when_the_viewer_may_use_it(
    world: World,
) -> None:
    visible = await seed(world.app, STANDARD, "Mine")
    hidden = await seed(world.app, ADMIN, "Hidden")
    catalogue_reads = SimpleNamespace(calls=[])

    async def get_template(actor: Principal, text: str) -> None:
        catalogue_reads.calls.append(text)

    async def resolve(text: str) -> Any:
        request = SimpleNamespace(
            method="GET",
            query_params=SimpleNamespace(getlist=lambda name: [text]),
            state=SimpleNamespace(),
        )
        async with world.app.state.runtime.database.session() as db:
            customs = CustomTemplateService(
                db,
                world.app.state.runtime.auth.clock,
                ActivityRecorder(db, world.app.state.runtime.auth.clock),
            )
            await template_forms.resolve_request_template(
                cast(Any, request),
                STANDARD,
                cast(Any, SimpleNamespace(get_template=get_template)),
                customs,
            )
        return request

    own = await resolve(f"custom:{visible}")
    other = await resolve(f"custom:{hidden}")
    catalogue = await resolve("1:heimdall")

    assert template_forms.bound_custom_ref(own) == f"custom:{visible}"
    assert template_forms.bound_custom(own).title == "Mine"  # type: ignore[union-attr]
    assert template_forms.bound_custom(other) is None and other.state.template is not None
    assert catalogue_reads.calls == ["1:heimdall"] and catalogue.state.template.custom is None


async def test_every_custom_template_page_is_served_without_cache_and_without_inline_code(
    standard_client: AsyncClient, world: World, git: GitRig
) -> None:
    template_id = await seed_git(world.app, git, STANDARD, "Repo")
    paths = [
        LIST,
        f"{LIST}/new",
        f"{LIST}/git/new",
        edit_path(template_id),
        f"{LIST}/{template_id}/delete",
        f"{LIST}/{template_id}/git/source",
        f"{LIST}/{template_id}/git/detach",
    ]

    responses = [await standard_client.get(path) for path in paths]
    catalogue = await standard_client.get("/templates/1/missing")

    assert [each.status_code for each in responses] == [OK] * len(paths)
    assert {each.headers["cache-control"] for each in responses} == {"no-store"}
    assert [inline_code_in(each.text) for each in responses] == [[]] * len(paths)
    assert catalogue.status_code == NOT_FOUND
    assert [len(set(ids)) == len(ids) for ids in map(ids_in, responses)] == [True] * len(paths)
    assert TOKEN not in "".join(each.text for each in responses)


def test_the_form_state_keeps_only_the_posted_fields_the_pages_define() -> None:
    posted = template_routes.Posted(
        scalars={"title": " T ", "kind": "swarm", "compose_file": "a\r\nb"},
        variables={"variable-3-name": "NAME", "variable-3-value": "v"},
    )

    state = posted.state(errors=cast(Mapping[str, str], {"title": "bad"}))

    assert (state.title, state.kind, state.compose_text) == ("T", "swarm", "a\nb")
    assert [row.name for row in state.rows[:1]] == ["NAME"]
    assert state.errors == {"title": "bad"}
