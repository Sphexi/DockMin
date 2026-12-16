"""The Git-backed stack pages: create from a repository, the Source panel, pull, edit and detach."""

import re

import pytest
from httpx import AsyncClient, Response

from app.db.repositories.stack_git_source import GitSourceFields, StackGitSourceRepository
from app.services import git_sync
from app.services.git_source import GIT_MESSAGES
from tests.auth_support import csrf_form
from tests.container_support import plant_control
from tests.docker_engine.container_engine import ContainerEngine
from tests.git_support import FakeGitRemote
from tests.stack_support import (  # noqa: F401
    job_id_of,
    settle_stack_job,
    stopped_stack_jobs,
)
from tests.web.environment_support import World
from tests.web.flash_support import flash_texts, land
from tests.web.stack_file_support import (
    PLAIN_FILE,
    SECRET_FILE,
    SeededFile,
    flat,
    seed_stack,
    stack_rows,
)

pytestmark = pytest.mark.usefixtures("stopped_stack_jobs")

OK, SEE_OTHER, BAD_REQUEST, FORBIDDEN, CONFLICT = 200, 303, 400, 403, 409
SERVICE_UNAVAILABLE, BAD_GATEWAY = 503, 502
NAME = "app"
SHOP = "shop"
URL = "https://git.example.test/team/app.git"
TOKEN = "ghp_SENTINEL-token-5521"
COMPOSE = "services:\n  web:\n    image: nginx:1\n"
NEWER_COMPOSE = f"{COMPOSE}    command: [sleep, '60']\n"
SHORT = 12
STALE_STAMP = "2000-01-01T00:00:00Z"
NOT_PULLED_PIN = "0123456789abcdef0123456789abcdef01234567"


class Repository:
    """The repository the fake Git client serves; replacing it moves the branch."""

    def __init__(self, compose: str = COMPOSE) -> None:
        self.remote = self.serving(compose)

    def serving(self, compose: str) -> FakeGitRemote:
        self.remote = FakeGitRemote({"compose.yaml": compose.encode()})
        return self.remote


@pytest.fixture
def repository(monkeypatch: pytest.MonkeyPatch, world: World) -> Repository:
    """Serve one repository to every Git stack service the application builds."""
    served = Repository()
    monkeypatch.setattr(git_sync, "GitRemote", lambda *, trust, **_: served.remote)
    return served


def stacks_path(world: World) -> str:
    return f"/environments/{world.remote_id}/stacks"


def create_fields(client: AsyncClient, **overrides: str) -> dict[str, str]:
    fields = {
        "name": NAME,
        "repository_url": URL,
        "ref_kind": "branch",
        "ref": "main",
        "compose_path": "compose.yaml",
        "token": TOKEN,
        "variable-0-name": "GREETING",
        "variable-0-value": "hello",
    }
    return csrf_form(client, **(fields | overrides))


async def create_from_repository(client: AsyncClient, world: World, **overrides: str) -> Response:
    created = await client.post(
        f"{stacks_path(world)}/-/git/new", data=create_fields(client, **overrides)
    )
    await settle_stack_job(world.app, job_id_of(created))
    return created


async def tab(client: AsyncClient, world: World, name: str, which: str) -> Response:
    return await client.get(f"{stacks_path(world)}/{name}", params={"tab": which})


def commit_of(page: Response) -> str:
    text = flat(page)
    marker = "Stored commit "
    return text.split(marker, 1)[1][:SHORT]


async def seed_git_stack(
    world: World,
    name: str,
    *,
    ref_kind: str = "branch",
    ref: str = "main",
    files: tuple[SeededFile, ...] = (),
) -> None:
    stack_id = await seed_stack(world.app, world.remote_id, name, COMPOSE, files=files)
    async with world.app.state.runtime.database.session() as db:
        await StackGitSourceRepository(
            db, world.app.state.runtime.vault, world.app.state.runtime.auth.clock
        ).insert(
            stack_id,
            GitSourceFields(
                repository_url=URL,
                ref_kind=ref_kind,  # type: ignore[arg-type]
                ref=ref,
                compose_path="compose.yaml",
                username="deploy",
            ),
            token=TOKEN,
        )


async def test_the_create_page_offers_a_second_form_and_a_repository_stack_is_created_and_shown(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = stacks_path(world)

    page = await admin_client.get(f"{base}/-/new")
    git_page = await admin_client.get(f"{base}/-/git/new")
    await create_from_repository(admin_client, world)
    overview = await tab(admin_client, world, NAME, "overview")
    file_tab = await tab(admin_client, world, NAME, "file")
    await seed_git_stack(world, SHOP, files=(PLAIN_FILE, SECRET_FILE))
    files_tab = await tab(admin_client, world, SHOP, "files")
    fragment = await admin_client.get(
        f"{base}/{NAME}", params={"tab": "overview"}, headers={"HX-Request": "true"}
    )
    rows = await stack_rows(
        world,
        "SELECT s.name, g.repository_url, g.ref_kind, g.ref_name, g.stored_commit, "
        "g.deployed_commit FROM stack s JOIN stack_git_source g ON g.stack_id = s.id "
        "WHERE s.name = ?",
        (NAME,),
    )
    events = await stack_rows(world, "SELECT action, detail FROM activity_event ORDER BY id")

    assert page.status_code == git_page.status_code == OK
    for shown in (flat(page), flat(git_page)):
        assert "From a repository" in shown or "Create stack from a repository" in shown
        assert "Full 40-character commit id" in shown
    assert 'type="password"' in git_page.text and 'name="ref_kind" value="commit"' in git_page.text
    assert 'name="repository_url"' in page.text and 'name="token"' in page.text
    commit = rows[0]["stored_commit"]
    assert [(r["name"], r["repository_url"], r["ref_kind"], r["ref_name"]) for r in rows] == [
        (NAME, URL, "branch", "main")
    ]
    assert commit == repository.remote.commit and rows[0]["deployed_commit"] == commit
    shown = flat(overview)
    assert f"Repository {URL}" in shown and "Reference Branch main" in shown
    assert (
        f"Stored commit {commit[:SHORT]}" in shown and f"Deployed commit {commit[:SHORT]}" in shown
    )
    assert "Pull from repository" in shown and "Edit source" in shown and "Detach" in shown
    assert "Token stored" in shown and "Pinned to commit" not in shown
    assert "read-only here" in flat(file_tab) and "Edit the file" not in flat(file_tab)
    assert "read-only here" in flat(files_tab) and "From the repository" in flat(files_tab)
    assert 'aria-label="Edit app.conf"' not in files_tab.text
    assert 'aria-label="Edit app.key"' in files_tab.text
    assert "<html" not in fragment.text and "Pull from repository" in fragment.text
    pages = "".join(r.text for r in (page, git_page, overview, file_tab, files_tab, fragment))
    assert TOKEN not in pages + str(events)


async def test_a_refused_create_shows_fixed_wording_keeps_the_input_and_stores_nothing(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    url = f"{stacks_path(world)}/-/git/new"

    invalid = await admin_client.post(
        url,
        data=create_fields(
            admin_client,
            repository_url="http://git.example.test/a.git",
            ref_kind="commit",
            ref="abc",
        ),
    )
    repository.remote.read_failure = "git_path_not_found"
    missing = await admin_client.post(url, data=create_fields(admin_client))
    repository.remote.read_failure = None
    repository.remote.resolve_failure = "git_busy"
    busy = await admin_client.post(url, data=create_fields(admin_client))
    more = await admin_client.post(
        url, data=create_fields(admin_client, rows="variable", ref="dev")
    )
    stored = await stack_rows(world, "SELECT name FROM stack")

    assert invalid.status_code == BAD_REQUEST
    assert "Use an address that starts with https://." in invalid.text
    assert "Enter the full 40-character commit id." in invalid.text
    assert 'value="http://git.example.test/a.git"' in invalid.text and TOKEN not in invalid.text
    assert missing.status_code == BAD_REQUEST
    assert GIT_MESSAGES["git_path_not_found"] in flat(missing) and TOKEN not in missing.text
    assert busy.status_code == 429 and GIT_MESSAGES["git_busy"] in flat(busy)
    assert more.status_code == OK and 'value="dev"' in more.text
    assert stored == []


async def test_pull_stores_a_newer_commit_reports_an_unchanged_one_and_refuses_a_stale_page(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = f"{stacks_path(world)}/{NAME}"
    await create_from_repository(admin_client, world)
    first = await tab(admin_client, world, NAME, "overview")
    stored = commit_of(first)
    pull = f"{base}/git/pull"

    repository.serving(NEWER_COMPOSE)
    changed = await land(
        admin_client,
        await admin_client.post(pull, data=csrf_form(admin_client, expected_commit=_full(first))),
    )
    after = await tab(admin_client, world, NAME, "overview")
    same = await land(
        admin_client,
        await admin_client.post(pull, data=csrf_form(admin_client, expected_commit=_full(after))),
    )
    stale = await admin_client.post(
        pull, data=csrf_form(admin_client, expected_commit=_full(first))
    )
    repository.remote.read_failure = "git_repository_not_found"
    refused = await admin_client.post(
        pull, data=csrf_form(admin_client, expected_commit=_full(after))
    )
    file_tab = await tab(admin_client, world, NAME, "file")

    assert commit_of(after) == repository.remote.commit[:SHORT] != stored
    assert any(
        t.startswith("Pulled ") and "nothing was deployed" in t for t in flash_texts(changed.text)
    )
    assert f"Already at {repository.remote.commit[:SHORT]}." in flash_texts(same.text)
    assert stale.status_code == CONFLICT and "The stack changed" in stale.text
    assert refused.status_code == BAD_REQUEST
    assert GIT_MESSAGES["git_repository_not_found"] in flat(refused)
    assert "command:" in file_tab.text and "sleep" in file_tab.text


def _full(page: Response) -> str:
    found = re.search(r'name="expected_commit" value="([0-9a-f]*)"', page.text)
    assert found is not None
    return found.group(1)


async def test_a_pinned_source_is_worded_as_pinned_and_a_pin_moves_by_edit_pull_and_redeploy(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = f"{stacks_path(world)}/{NAME}"
    await create_from_repository(admin_client, world)
    form = await admin_client.get(f"{base}/git/source")
    stamp = _hidden(form, "expected_updated_at")
    first_commit = repository.remote.commit
    pinned_to = repository.serving(NEWER_COMPOSE).commit

    saved = await land(
        admin_client,
        await admin_client.post(
            f"{base}/git/source",
            data=csrf_form(
                admin_client,
                repository_url=URL,
                ref_kind="commit",
                ref=pinned_to.upper(),
                compose_path="compose.yaml",
                expected_updated_at=stamp,
            ),
        ),
    )
    moved = flat(await tab(admin_client, world, NAME, "overview"))
    stale = await admin_client.post(
        f"{base}/git/source",
        data=csrf_form(
            admin_client,
            repository_url=URL,
            ref_kind="branch",
            ref="main",
            compose_path="compose.yaml",
            expected_updated_at=STALE_STAMP,
        ),
    )
    pulled = await land(
        admin_client,
        await admin_client.post(
            f"{base}/git/pull",
            data=csrf_form(admin_client, expected_commit=first_commit),
        ),
    )
    settled = flat(await tab(admin_client, world, NAME, "overview"))
    events = await stack_rows(
        world,
        "SELECT action, json_extract(detail, '$.ref_kind_before') AS before, "
        "json_extract(detail, '$.ref_kind') AS kind FROM activity_event "
        "WHERE action IN ('stack_git_source_updated', 'stack_updated') AND result = 'success' "
        "ORDER BY id",
    )

    assert "Source saved. Nothing was fetched" in " ".join(flash_texts(saved.text))
    assert f"Pinned to commit {pinned_to}" in moved
    assert "Automation skips" in moved or "so automation skips this stack" in moved
    assert "Pull stores the pinned commit's files" in moved
    assert f"Pinned to commit {pinned_to}" in settled
    assert "Pull stores the pinned commit's files" not in settled
    assert any(t.startswith("Pulled ") for t in flash_texts(pulled.text))
    assert stale.status_code == CONFLICT and "The stack changed" in stale.text
    assert [
        (e["action"], e["before"], e["kind"])
        for e in events
        if e["action"] == "stack_git_source_updated"
    ] == [("stack_git_source_updated", "branch", "commit")]
    assert NOT_PULLED_PIN not in settled


def _hidden(page: Response, name: str) -> str:
    found = re.search(rf'name="{name}" value="([^"]*)"', page.text)
    assert found is not None, name
    return found.group(1)


async def test_the_edit_page_of_a_repository_stack_posts_no_file_and_detach_makes_it_editable(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = f"{stacks_path(world)}/{NAME}"
    await create_from_repository(admin_client, world)
    before = await stack_rows(world, "SELECT compose_file FROM stack")

    edit = await admin_client.get(f"{base}/edit")
    saved = await admin_client.post(
        f"{base}/edit",
        data=csrf_form(
            admin_client,
            expected_file_digest=_hidden(edit, "expected_file_digest"),
            expected_inputs_digest=_hidden(edit, "expected_inputs_digest"),
            next="save",
            **{
                "variable-0-name": "GREETING",
                "variable-0-value": "changed",
                "variable-0-stored": "1",
            },
        ),
    )
    confirm = await admin_client.get(f"{base}/git/detach")
    source_before = await stack_rows(world, "SELECT updated_at FROM stack_git_source")
    detached = await land(
        admin_client,
        await admin_client.post(
            f"{base}/git/detach",
            data=csrf_form(admin_client, expected_updated_at=source_before[0]["updated_at"]),
        ),
    )
    editable = await admin_client.get(f"{base}/edit")
    after = await stack_rows(world, "SELECT compose_file FROM stack")
    sources = await stack_rows(world, "SELECT id FROM stack_git_source")
    again = await admin_client.get(f"{base}/git/detach")

    assert 'name="compose_file"' not in edit.text and "read-only here" in flat(edit)
    assert COMPOSE.splitlines()[1].strip() in edit.text
    assert saved.status_code == SEE_OTHER
    assert f"Detach stack {NAME}" in flat(confirm) and "keeps its Compose file" in flat(confirm)
    assert any("Detached" in t for t in flash_texts(detached.text))
    assert 'name="compose_file"' in editable.text
    assert before == after and sources == []
    assert again.status_code == CONFLICT and "Not deployed from a repository" in again.text


async def test_a_reader_sees_the_source_without_controls_and_every_change_is_refused(
    admin_client: AsyncClient,
    standard_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = f"{stacks_path(world)}/{SHOP}"
    await seed_git_stack(world, SHOP)
    await plant_control(world.app, world.remote_id, "stack", SHOP, public=True, level="read")

    reader = await standard_client.get(base)
    writer = await admin_client.get(base)
    gets = [await standard_client.get(f"{base}/git/{page}") for page in ("source", "detach")]
    posts = [
        await standard_client.post(f"{base}/git/{page}", data=csrf_form(standard_client))
        for page in ("pull", "source", "detach")
    ]
    after = await stack_rows(world, "SELECT id FROM stack_git_source")

    assert URL in flat(reader) and "Branch main" in flat(reader)
    assert "Pull from repository" not in flat(reader) and "Credentials" not in flat(reader)
    assert "Pull from repository" in flat(writer) and "Token stored for deploy" in flat(writer)
    assert [r.status_code for r in gets] == [FORBIDDEN] * 2
    assert [r.status_code for r in posts] == [FORBIDDEN] * 3
    assert len(after) == 1


async def test_without_git_sources_the_pages_say_so_and_every_route_answers_unavailable(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = stacks_path(world)
    await seed_git_stack(world, SHOP)
    world.app.state.runtime.git_fetch_slots = None

    create_page = await admin_client.get(f"{base}/-/new")
    git_page = await admin_client.get(f"{base}/-/git/new")
    posted = await admin_client.post(f"{base}/-/git/new", data=create_fields(admin_client))
    pull = await admin_client.post(f"{base}/{SHOP}/git/pull", data=csrf_form(admin_client))
    source = await admin_client.get(f"{base}/{SHOP}/git/source")

    assert "Git sources are not available on this server." in flat(create_page)
    assert 'name="repository_url"' not in create_page.text
    assert [r.status_code for r in (git_page, posted, pull, source)] == [SERVICE_UNAVAILABLE] * 4
    assert "Git sources are not available" in flat(git_page)


async def test_a_failed_source_edit_shows_each_field_error_and_the_token_is_never_echoed(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    base = f"{stacks_path(world)}/{SHOP}"
    await seed_git_stack(world, SHOP)

    form = await admin_client.get(f"{base}/git/source")
    refused = await admin_client.post(
        f"{base}/git/source",
        data=csrf_form(
            admin_client,
            repository_url="https://user@git.example.test/a.git",
            ref_kind="tag",
            ref="v1..2",
            compose_path="../x",
            token=TOKEN,
            expected_updated_at=_hidden(form, "expected_updated_at"),
        ),
    )

    assert form.status_code == OK and 'value="deploy"' in form.text
    assert "A token is stored. Leave this empty to keep it." in flat(form)
    assert TOKEN not in form.text and TOKEN not in refused.text
    assert refused.status_code == BAD_REQUEST
    assert "Leave the user name and token out of the address." in refused.text
    assert 'value="v1..2"' in refused.text and "A token is stored" in flat(refused)


async def test_the_compose_tab_offers_save_as_template_with_the_stack_named(
    admin_client: AsyncClient,
    world: World,
    stack_host: ContainerEngine,
    repository: Repository,
) -> None:
    await seed_stack(world.app, world.remote_id, SHOP, COMPOSE)

    page = await tab(admin_client, world, SHOP, "file")

    assert "Save as template" in flat(page)
    assert f"environment_id={world.remote_id}&amp;stack={SHOP}&amp;kind=compose" in page.text


async def test_an_unreachable_host_still_shows_a_repository_stack_without_an_editable_file(
    admin_client: AsyncClient, world: World, repository: Repository
) -> None:
    base = f"{stacks_path(world)}/{NAME}"
    await seed_git_stack(world, NAME)

    edit = await admin_client.get(f"{base}/edit")
    validated = await admin_client.post(
        f"{base}/validate",
        data=csrf_form(admin_client, compose_file="services: {}", **{"variable-0-name": ""}),
    )

    assert edit.status_code == OK
    assert 'name="compose_file"' not in edit.text and "read-only here" in flat(edit)
    assert validated.status_code in {OK, BAD_REQUEST}
    assert 'name="compose_file"' not in validated.text
