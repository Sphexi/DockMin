"""Submitting a reviewed Swarm stack redeploy or remove: what the request and the job decide."""

from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient, Response

import app.web.swarm_stack_manage_routes as routes
from app.services.stack_deploy import StackRejected
from app.services.stack_jobs import StackProgress, StackReview
from tests.access_support import ADMIN
from tests.docker_engine.swarm_engine import ServicePort, SwarmEngine
from tests.stack_support import job_id_of, settle_stack_job
from tests.swarm_stack_support import compose_commands
from tests.web.environment_support import World, rows
from tests.web.image_support import make_set
from tests.web.registry_support import visible_text
from tests.web.test_swarm_stack_pages import (
    CONFLICT,
    JOB_ID_PLACEHOLDER,
    NAME,
    OK,
    REGISTRY_IMAGE,
    SEE_OTHER,
    STALE_DIGEST,
    Browser,
    base,
    create_shop,
    hidden,
    hidden_choice,
    namespace_service,
)

CHANGED = "This stack changed since you reviewed it; nothing was changed."
NOTHING_SENT = "Nothing was sent to the cluster."
REVIEW_AGAIN = "Review the redeploy again"
CHOICES_LOST = "The credential sets chosen for this redeploy were not kept."
PORT = 18080
PORT_FILE = f"services:\n  web:\n    image: busybox:latest\n    ports: ['{PORT}:80']\n"
EXTERNAL_CONFIGS = ("alpha", "beta")
EXTERNAL_FILE = """\
services:
  web:
    image: busybox:latest
    configs: [alpha, beta]
configs:
  alpha: {external: true}
  beta: {external: true}
"""
REGISTRY_FILE = f"services:\n  web:\n    image: {REGISTRY_IMAGE}\n"
BOUND_FIELDS = ("expected_file_digest", "expected_inputs_digest", "expected_plan")


def bound(review: Response) -> dict[str, str]:
    return {name: hidden(review, name) for name in BOUND_FIELDS}


async def failures(world: World, action: str) -> list[Any]:
    return await rows(
        world,
        "SELECT detail FROM activity_event "
        f"WHERE action = '{action}' AND result = 'failure' ORDER BY id",
    )


async def finished(browser: Browser, world: World, response: Response) -> Response:
    """Wait for the job a submit started and return its page."""
    job_id = job_id_of(response)
    await settle_stack_job(world.app, job_id)
    return await browser.get(f"{base(world)}/-/jobs/{job_id}")


async def test_a_submit_runs_no_compose_and_reads_nothing_from_the_host_before_the_redirect(
    admin_client: AsyncClient,
    swarm_stacks_world: World,
    swarm_host: SwarmEngine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    await create_shop(browser, world)
    review = await browser.get(f"{root}/{NAME}/redeploy")
    removing = await browser.get(f"{root}/{NAME}/remove")
    started: list[tuple[str, StackReview]] = []

    def start(*arguments: Any, review: StackReview, **_: Any) -> str:
        started.append((arguments[3], review))
        return JOB_ID_PLACEHOLDER

    monkeypatch.setattr(routes, "start_stack_job", start)
    runs = compose_commands(tmp_path / "swarm-compose")
    swarm_host.requests.clear()

    redeploy = await browser.post(
        f"{root}/{NAME}/redeploy", data=browser.form(**bound(review), remove_orphans="yes")
    )
    remove = await browser.post(
        f"{root}/{NAME}/remove",
        data=browser.form(
            expected_stack_id=hidden(removing, "expected_stack_id"),
            expected_members=hidden(removing, "expected_members"),
        ),
    )

    assert redeploy.status_code == SEE_OTHER and remove.status_code == SEE_OTHER
    assert started == [("redeploy", StackReview(remove_orphans=True)), ("remove", StackReview())]
    assert compose_commands(tmp_path / "swarm-compose") == runs
    assert swarm_host.paths() == []


async def test_a_submit_with_a_missing_or_stale_stored_value_is_refused_without_a_job(
    admin_client: AsyncClient, swarm_stacks_world: World
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    await create_shop(browser, world)
    fields = bound(await browser.get(f"{root}/{NAME}/redeploy"))
    stack_id = hidden(await browser.get(f"{root}/{NAME}/remove"), "expected_stack_id")

    async def redeploy(**posted: str) -> Response:
        return await browser.post(f"{root}/{NAME}/redeploy", data=browser.form(**posted))

    no_plan = await redeploy(**{k: v for k, v in fields.items() if k != "expected_plan"})
    no_inputs = await redeploy(**{k: v for k, v in fields.items() if k != "expected_inputs_digest"})
    stale_file = await redeploy(**fields | {"expected_file_digest": STALE_DIGEST})
    no_members = await browser.post(
        f"{root}/{NAME}/remove", data=browser.form(expected_stack_id=stack_id)
    )

    assert {r.status_code for r in (no_plan, no_inputs, stale_file, no_members)} == {CONFLICT}
    assert CHANGED in visible_text(no_plan.text) and f"{root}/{NAME}/redeploy" in no_plan.text
    redeploys = await failures(world, "stack_redeployed")
    assert len(redeploys) == 3
    assert all("changed_since_review" in row["detail"] for row in redeploys)
    assert len(await failures(world, "stack_removed")) == 1


async def test_a_plan_that_went_stale_is_refused_once_on_the_job_page_with_the_way_back(
    admin_client: AsyncClient, swarm_stacks_world: World, swarm_host: SwarmEngine
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    await create_shop(browser, world)
    review = await browser.get(f"{root}/{NAME}/redeploy", params={"remove_orphans": "yes"})
    removing = await browser.get(f"{root}/{NAME}/remove")
    swarm_host.add_service(namespace_service(NAME, f"{NAME}_late"))
    sent = swarm_host.mutating()

    redeploy = await finished(
        browser,
        world,
        await browser.post(
            f"{root}/{NAME}/redeploy", data=browser.form(**bound(review), remove_orphans="yes")
        ),
    )
    remove = await finished(
        browser,
        world,
        await browser.post(
            f"{root}/{NAME}/remove",
            data=browser.form(
                expected_stack_id=hidden(removing, "expected_stack_id"),
                expected_members=hidden(removing, "expected_members"),
            ),
        ),
    )

    for page in (redeploy, remove):
        assert CHANGED in visible_text(page.text) and NOTHING_SENT in page.text
    assert REVIEW_AGAIN in redeploy.text and CHOICES_LOST not in redeploy.text
    assert f'href="{root}/{NAME}/redeploy?remove_orphans=yes"' in redeploy.text
    assert f'href="{root}/{NAME}/remove"' in remove.text
    assert swarm_host.mutating() == sent
    for action in ("stack_redeployed", "stack_removed"):
        recorded = await failures(world, action)
        assert len(recorded) == 1 and "changed_since_review" in recorded[0]["detail"]


async def test_a_port_taken_after_the_review_is_refused_on_the_job_page(
    admin_client: AsyncClient, swarm_stacks_world: World, swarm_host: SwarmEngine
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    await create_shop(browser, world, file=PORT_FILE)
    review = await browser.get(f"{root}/{NAME}/redeploy")
    swarm_host.published_service("other", [ServicePort(PORT)])
    sent = swarm_host.mutating()

    page = await finished(
        browser,
        world,
        await browser.post(f"{root}/{NAME}/redeploy", data=browser.form(**bound(review))),
    )

    assert f"{PORT}" in page.text and "already published" in page.text and NOTHING_SENT in page.text
    assert REVIEW_AGAIN in page.text and swarm_host.mutating() == sent
    assert len(await failures(world, "stack_redeployed")) == 1


async def test_external_objects_deleted_after_the_review_are_each_named_on_the_job_page(
    admin_client: AsyncClient, swarm_stacks_world: World, swarm_host: SwarmEngine
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    for name in EXTERNAL_CONFIGS:
        swarm_host.add_config(name, b"x")
    await create_shop(browser, world, file=EXTERNAL_FILE)
    review = await browser.get(f"{root}/{NAME}/redeploy")
    swarm_host.configs.clear()

    page = await finished(
        browser,
        world,
        await browser.post(f"{root}/{NAME}/redeploy", data=browser.form(**bound(review))),
    )

    text = visible_text(page.text)
    assert "The operation was refused because of 2 problems." in text and NOTHING_SENT in text
    first, second = (text.index(f"configs.{name}") for name in EXTERNAL_CONFIGS)
    assert first < second
    assert text.count("This config is not available.") == len(EXTERNAL_CONFIGS)


async def test_a_credential_choice_still_needed_is_reported_by_the_job_and_made_on_the_review(
    admin_client: AsyncClient, swarm_stacks_world: World, swarm_host: SwarmEngine
) -> None:
    world, root = swarm_stacks_world, base(swarm_stacks_world)
    browser = Browser(admin_client)
    await make_set(admin_client, world, "alpha", default=True)
    await make_set(admin_client, world, "beta")
    refused = await browser.post(
        f"{root}/-/new", data=browser.form(name="Reg", compose_file=REGISTRY_FILE)
    )
    stored = await rows(world, "SELECT id FROM stack")
    asked_by_create = [path for path in swarm_host.paths() if "/distribution/" in path]
    chosen = {
        "credential-0-reference": REGISTRY_IMAGE,
        "credential-0-choice": hidden_choice(refused),
    }
    created = await browser.post(
        f"{root}/-/new", data=browser.form(name="Reg", compose_file=REGISTRY_FILE, **chosen)
    )
    await finished(browser, world, created)
    async with world.app.state.runtime.database.session() as db:
        await db.execute("DELETE FROM image_credential_binding")
    review = await browser.post(f"{root}/Reg/redeploy/review", data=browser.form(**chosen))

    unchosen = await finished(
        browser,
        world,
        await browser.post(f"{root}/Reg/redeploy", data=browser.form(**bound(review))),
    )
    stale = await finished(
        browser,
        world,
        await browser.post(
            f"{root}/Reg/redeploy",
            data=browser.form(**bound(review) | {"expected_plan": STALE_DIGEST}, **chosen),
        ),
    )
    picker = await browser.get(f"{root}/Reg/redeploy")

    assert refused.status_code == CONFLICT and stored == [] and asked_by_create == []
    assert "An image needs a credential set." in unchosen.text
    assert REGISTRY_IMAGE in unchosen.text
    assert f'href="{root}/Reg/redeploy"' in unchosen.text and CHOICES_LOST not in unchosen.text
    assert CHANGED in visible_text(stale.text) and CHOICES_LOST in stale.text
    assert picker.status_code == OK and "credential-0-reference" in picker.text
    recorded = [row["detail"] for row in await failures(world, "stack_redeployed")]
    assert len(recorded) == 2
    assert "credential_choice_required" in recorded[0] and "changed_since_review" in recorded[1]


@pytest.mark.parametrize(("kind", "section"), [("compose", "stacks"), ("swarm", "swarm/stacks")])
async def test_a_job_page_of_either_kind_lists_each_problem_escaped(
    admin_client: AsyncClient, swarm_stacks_world: World, kind: Any, section: str
) -> None:
    world = swarm_stacks_world

    async def refuse(_: StackProgress) -> Any:
        raise StackRejected(
            {"services.web.<b>": "Not <i>this</i>.", "name": "Too long."}, "invalid"
        )

    jobs = world.app.state.runtime.engine.stack_jobs
    job_id = jobs.start("redeploy", ADMIN, world.remote_id, NAME, refuse, stack_kind=kind)
    await settle_stack_job(world.app, job_id)

    page = await admin_client.get(f"/environments/{world.remote_id}/{section}/-/jobs/{job_id}")

    assert page.status_code == OK
    assert "services.web.&lt;b&gt;</span>: Not &lt;i&gt;this&lt;/i&gt;.</li>" in page.text
    assert "<li>Too long.</li>" in page.text
