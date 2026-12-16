"""The job that deletes environments with a long activity history, and its page."""

import asyncio
import re

import pytest
from httpx import AsyncClient, Response

from app.auth.principal import Principal
from app.services.image_jobs import JobProgress, JobResult
from tests.auth_support import ADMIN_ID, ADMIN_USERNAME, csrf_form
from tests.web.environment_support import DOWN_NAME, LOCAL_NAME, World, rows
from tests.web.flash_support import location
from tests.web.registry_support import visible_text

OK, NO_CONTENT, SEE_OTHER, FORBIDDEN, NOT_FOUND, TOO_MANY = 200, 204, 303, 403, 404, 429
HTMX = {"HX-Request": "true"}
NOSCRIPT_REFRESH = '<noscript><meta http-equiv="refresh" content="5"></noscript>'
JOB_LINK = re.compile(r"^/environments/delete/jobs/([A-Za-z0-9_-]{22})$")
ADMIN = Principal(ADMIN_ID, ADMIN_USERNAME, "administrator")
STRANGER = Principal(999, "stranger", "administrator")
WAIT_SECONDS = 30
EVENTS = 5
RESULT_TOKEN = "A" * 32


async def give_history(world: World, environment_id: int, count: int = EVENTS) -> None:
    world.app.state.runtime.engine.detach_batch = 1
    async with world.app.state.runtime.database.session() as db:
        await db.execute(
            "WITH RECURSIVE n (i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?) "
            "INSERT INTO activity_event (category, actor_type, actor_user_id, environment_id, "
            "target_type, action, result, occurred_at) SELECT 'user_action', 'user', ?, ?, "
            "'container', 'container_started', 'success', '2026-01-01T00:00:00Z' FROM n",
            (count, ADMIN_ID, environment_id),
        )


async def post_delete(client: AsyncClient, *environments: tuple[int, str]) -> Response:
    ids, names = zip(*environments, strict=True)
    return await client.post(
        "/environments/delete",
        data=csrf_form(client) | {"id": [str(i) for i in ids], "expected_name": list(names)},
    )


def job_of(response: Response) -> str:
    found = JOB_LINK.match(location(response))
    assert found is not None, location(response)
    return found.group(1)


async def settle(world: World, job_id: str) -> None:
    task = world.app.state.runtime.engine.image_jobs._jobs[job_id].task
    done, _ = await asyncio.wait({task}, timeout=WAIT_SECONDS)
    assert done, "the job did not finish"


async def deletions(world: World) -> list[dict[str, object]]:
    return await rows(
        world,
        "SELECT result, actor_user_id, target_id, request_id IS NOT NULL AS requested, "
        "json_extract(detail, '$.reason') AS reason "
        "FROM activity_event WHERE action = 'environment_deleted' ORDER BY id",
    )


async def test_a_long_history_is_deleted_by_a_job_whose_page_leads_to_the_result_without_script(
    admin_client: AsyncClient, standard_client: AsyncClient, world: World
) -> None:
    await give_history(world, world.down_id)

    started = await post_delete(admin_client, (world.down_id, DOWN_NAME), (world.local_id, "stale"))
    job_id = job_of(started)
    await settle(world, job_id)
    page = await admin_client.get(location(started))
    other = await standard_client.get(location(started))
    result_link = re.search(r'href="(/results/[^"]+)"', page.text)
    assert result_link is not None, page.text
    result = await admin_client.get(result_link.group(1))

    assert started.status_code == SEE_OTHER
    assert (page.status_code, other.status_code) == (OK, FORBIDDEN)
    assert NOSCRIPT_REFRESH not in page.text and "hx-trigger" not in page.text
    assert "1 of 2 deleted." in visible_text(page.text) and "Incomplete" in page.text
    assert DOWN_NAME in result.text and LOCAL_NAME in result.text
    assert await deletions(world) == [
        {
            "result": "success",
            "actor_user_id": ADMIN_ID,
            "target_id": str(world.down_id),
            "requested": 1,
            "reason": None,
        },
        {
            "result": "failure",
            "actor_user_id": ADMIN_ID,
            "target_id": str(world.local_id),
            "requested": 1,
            "reason": "ValidationFailed",
        },
    ]
    kept = await rows(
        world,
        "SELECT environment_id, count(*) AS total FROM activity_event "
        "WHERE action = 'container_started' GROUP BY environment_id",
    )
    assert kept == [{"environment_id": None, "total": EVENTS}]


async def test_a_running_deletion_shows_its_progress_and_its_poll_opens_the_result(
    admin_client: AsyncClient, world: World
) -> None:
    jobs = world.app.state.runtime.engine.image_jobs
    release = asyncio.Event()

    async def run(progress: JobProgress) -> JobResult:
        progress.on_items(2000, 8000)
        await release.wait()
        return JobResult("done", flags={"result": RESULT_TOKEN})

    job_id = jobs.start("environment_delete", ADMIN, world.down_id, DOWN_NAME, run)
    foreign = jobs.start("environment_delete", STRANGER, world.down_id, DOWN_NAME, run)
    path = f"/environments/delete/jobs/{job_id}"
    await asyncio.sleep(0)

    page = await admin_client.get(path)
    polled = await admin_client.get(path, headers=HTMX)
    hidden = await admin_client.get(f"/environments/delete/jobs/{foreign}")
    jobs.cancel(job_id, ADMIN)
    release.set()
    await settle(world, job_id)
    await settle(world, foreign)
    finished = await admin_client.get(path, headers=HTMX)

    assert NOSCRIPT_REFRESH in page.text
    assert "Detached 2,000 of about 8,000 activity entries" in visible_text(page.text)
    assert "<html" not in polled.text and f'hx-get="{path}"' in polled.text
    assert 'max="8000" value="2000"' in polled.text
    assert hidden.status_code == NOT_FOUND
    assert finished.status_code == NO_CONTENT
    assert finished.headers["HX-Redirect"].endswith(f"/results/{RESULT_TOKEN}")


async def test_a_deletion_over_the_job_limit_is_refused_and_changes_nothing(
    admin_client: AsyncClient, world: World
) -> None:
    await give_history(world, world.down_id)
    release = asyncio.Event()

    async def run(progress: JobProgress) -> JobResult:
        await release.wait()
        return JobResult("done")

    jobs = world.app.state.runtime.engine.image_jobs
    held = [jobs.start("onboarding_review", ADMIN, world.local_id, "x", run) for _ in range(2)]

    refused = await post_delete(admin_client, (world.down_id, DOWN_NAME))
    release.set()
    for job_id in held:
        await settle(world, job_id)

    attached = await rows(
        world,
        "SELECT count(*) AS total FROM activity_event WHERE environment_id = ?",
        (world.down_id,),
    )
    assert refused.status_code == TOO_MANY
    assert "You have 2 jobs running" in visible_text(refused.text)
    assert attached == [{"total": EVENTS}]
    assert await deletions(world) == []


async def test_a_shutdown_ends_the_job_between_batches_with_one_failure_row(
    admin_client: AsyncClient, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await give_history(world, world.down_id)
    engine = world.app.state.runtime.engine
    moved = asyncio.Event()
    on_items = JobProgress.on_items

    def reported(progress: JobProgress, done: int, total: int) -> None:
        on_items(progress, done, total)
        if done:
            engine.sections.refuse_new()
            moved.set()

    monkeypatch.setattr(JobProgress, "on_items", reported)
    job_id = job_of(await post_delete(admin_client, (world.down_id, DOWN_NAME)))
    async with asyncio.timeout(WAIT_SECONDS):
        await moved.wait()

    await engine.image_jobs.aclose()

    assert engine.image_jobs.view(job_id, ADMIN).state == "cancelled"
    assert engine.sections.labels == ()
    assert [(row["result"], row["reason"]) for row in await deletions(world)] == [
        ("failure", "shutdown")
    ]
    assert await rows(world, "SELECT name FROM environment WHERE id = ?", (world.down_id,)) == [
        {"name": DOWN_NAME}
    ]
