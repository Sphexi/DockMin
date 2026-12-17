"""EngineSelfProbe: what an environment's Engine says about a candidate container id."""

import json
from typing import Any

import pytest

from app.docker_engine.errors import EngineError
from app.docker_engine.swarm_resources import TASK_LIST_BYTES
from app.self_identity import ContainerFacts, EnvironmentRef
from app.services.self_identity_probe import EngineSelfProbe, TasksUnsettled
from app.wiring.access import host_clients_of
from app.wiring.instance import build_self_probe
from tests.access_support import ENV_A, ENV_B, container_id
from tests.docker_engine.fake_engine import Reply, error_reply
from tests.docker_engine.swarm_engine import MANAGER, WORKER, SwarmEngine, plain_spec
from tests.runtime_support import partial_runtime
from tests.services.conftest import ContainerRig, SwarmRig
from tests.support import present

CANDIDATE = container_id(0xD0C)
SOMEONE_ELSE = container_id(0xE1)
HOSTNAME = CANDIDATE[:12]
PROJECT = "dockmin-stack"
SERVICE = "s" * 25
NODE = "n" * 25
NODE_LABEL = "com.docker.swarm.node.id"
SERVICE_LABEL = "com.docker.swarm.service.id"
COMPOSE_LABEL = "com.docker.compose.project"
TASK_LABEL = "com.docker.swarm.task.id"
TASK = "t" * 25
MANAGER_REF = EnvironmentRef(ENV_A, "tcp_tls", is_swarm=True)
STUCK_FOR_SECONDS = 120.0


def probe_of(database: Any, runtime: Any, engine: Any) -> EngineSelfProbe:
    state = partial_runtime(database=database, auth=runtime, engine=engine)
    return build_self_probe(state)


class TaskLists:
    """Serves the host's task lists, with more than the client reads for the chosen filters."""

    def __init__(self, host: SwarmEngine) -> None:
        self.too_large: list[set[str]] = []
        self.asked: list[dict[str, list[str]]] = []
        self._serve = host._tasks

    def serve(self, parts: list[str], query: dict[str, str]) -> Reply:
        filters = json.loads(query["filters"])
        del filters["desired-state"]
        self.asked.append(filters)
        if set(filters) in self.too_large:
            return Reply(200, b"[" + b" " * TASK_LIST_BYTES + b"]")
        return self._serve(parts, query)


@pytest.fixture
def probe(rig: ContainerRig) -> EngineSelfProbe:
    return probe_of(rig.database, rig.runtime, rig.engine)


def add_self(rig: ContainerRig, **config: Any) -> None:
    rig.host.add(
        CANDIDATE,
        "dockmin",
        config={"Image": "dockmin:1", "Hostname": HOSTNAME, "Labels": {}, **config},
        mounts=[
            {"Type": "volume", "Name": "dockmin-data", "Destination": "/data", "RW": True},
            {"Type": "bind", "Source": "/srv/key", "Destination": "/key", "RW": False},
            {"Type": "volume", "Name": "", "Destination": "/anonymous", "RW": True},
        ],
    )


class TestEnvironments:
    async def test_every_environment_is_listed_with_its_connection_kind(
        self, probe: EngineSelfProbe
    ) -> None:
        refs = await probe.environments()

        assert {(ref.environment_id, ref.connection_kind, ref.is_swarm) for ref in refs} == {
            (ENV_A, "tcp_tls", False),
            (ENV_B, "unix_socket", False),
        }

    async def test_each_environment_carries_the_address_its_row_stores(
        self, rig: ContainerRig, probe: EngineSelfProbe
    ) -> None:
        await rig.db.execute("UPDATE environment SET url = 'tcp://moved:1' WHERE id = ?", (ENV_A,))
        await rig.db.execute("UPDATE environment SET socket_path = '/s' WHERE id = ?", (ENV_B,))

        refs = await probe.environments()

        assert {ref.environment_id: ref.address for ref in refs} == {
            ENV_A: "tcp://moved:1",
            ENV_B: "/s",
        }

    async def test_a_swarm_environment_is_marked(self, swarm: SwarmRig) -> None:
        refs = await probe_of(swarm.database, swarm.runtime, swarm.engine).environments()

        assert {ref.environment_id: ref.is_swarm for ref in refs} == {ENV_A: True, ENV_B: True}


class TestInspect:
    async def test_the_container_is_described_by_its_volumes_and_labels(
        self, rig: ContainerRig, probe: EngineSelfProbe
    ) -> None:
        add_self(rig, Labels={COMPOSE_LABEL: PROJECT, SERVICE_LABEL: SERVICE, NODE_LABEL: NODE})

        found = await probe.inspect(EnvironmentRef(ENV_B, "unix_socket"), CANDIDATE)

        assert found == ContainerFacts(
            container_id=CANDIDATE,
            name="dockmin",
            hostname=HOSTNAME,
            volumes=frozenset({"dockmin-data"}),
            compose_project=PROJECT,
            swarm_service_id=SERVICE,
            swarm_node_id=NODE,
            mount_sources=frozenset({"/srv/key"}),
        )

    async def test_a_container_without_labels_has_none_of_them(
        self, rig: ContainerRig, probe: EngineSelfProbe
    ) -> None:
        add_self(rig)

        found = await probe.inspect(EnvironmentRef(ENV_B, "unix_socket"), CANDIDATE)

        assert (
            present(found).compose_project,
            present(found).swarm_service_id,
            present(found).swarm_node_id,
        ) == (
            None,
            None,
            None,
        )

    @pytest.mark.parametrize(
        ("labels", "task_id"),
        [({TASK_LABEL: TASK, SERVICE_LABEL: SERVICE}, TASK), ({}, ""), ({NODE_LABEL: NODE}, None)],
        ids=["a-task", "no-task", "unclear"],
    )
    async def test_the_labels_say_which_swarm_task_the_container_is_if_any(
        self,
        rig: ContainerRig,
        probe: EngineSelfProbe,
        labels: dict[str, str],
        task_id: str | None,
    ) -> None:
        add_self(rig, Labels=labels)

        found = await probe.inspect(EnvironmentRef(ENV_B, "unix_socket"), CANDIDATE)

        assert present(found).swarm_task_id == task_id

    async def test_an_environment_without_the_container_answers_none_and_asks_for_no_tasks(
        self, rig: ContainerRig, probe: EngineSelfProbe
    ) -> None:
        found = await probe.inspect(EnvironmentRef(ENV_B, "unix_socket"), CANDIDATE)

        assert found is None
        assert rig.host.calls("GET", "/tasks") == []

    async def test_a_container_whose_name_is_the_candidate_but_whose_id_differs_is_refused(
        self, rig: ContainerRig, probe: EngineSelfProbe
    ) -> None:
        rig.host.add(SOMEONE_ELSE, CANDIDATE)

        found = await probe.inspect(EnvironmentRef(ENV_B, "unix_socket"), CANDIDATE)

        assert found is None


class TestSwarmTasks:
    async def test_a_running_task_of_the_exact_container_id_stands_in_for_the_container(
        self, swarm: SwarmRig
    ) -> None:
        service_id = swarm.host.add_service(plain_spec("dockmin"))
        task = swarm.host.tasks[swarm.host.service_tasks(service_id)[0]]
        task_container = task["Status"]["ContainerStatus"]["ContainerID"]
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(MANAGER_REF, task_container, None)

        assert found is not None
        assert found.hostname is None
        assert found.swarm_service_id == service_id
        assert found.swarm_node_id == task["NodeID"] == MANAGER

    async def test_a_swarm_with_no_task_of_that_id_answers_none(self, swarm: SwarmRig) -> None:
        swarm.host.add_service(plain_spec("dockmin"))
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(MANAGER_REF, CANDIDATE, None)

        assert found is None

    async def test_a_manager_that_does_not_answer_for_its_tasks_is_unreadable_not_empty(
        self, swarm: SwarmRig
    ) -> None:
        swarm.host.outage.add("tasks")
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        with pytest.raises(EngineError):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)

    async def test_any_other_engine_failure_listing_tasks_is_raised(self, swarm: SwarmRig) -> None:
        swarm.host.route("GET", "/tasks", error_reply(500))
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        with pytest.raises(EngineError):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)

    async def test_a_named_task_that_reports_the_container_is_read_alone(
        self, swarm: SwarmRig
    ) -> None:
        service_id = swarm.host.add_service(plain_spec("dockmin"))
        [task_id] = swarm.host.service_tasks(service_id)
        swarm.host.tasks[task_id]["Status"]["ContainerStatus"]["ContainerID"] = CANDIDATE
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(MANAGER_REF, CANDIDATE, task_id)

        assert present(found).swarm_service_id == service_id
        assert swarm.host.calls("GET", "/tasks") == []

    @pytest.mark.parametrize("named", ["invented", "anothers", "silent"])
    async def test_a_named_task_that_does_not_report_the_container_is_not_believed(
        self, swarm: SwarmRig, named: str
    ) -> None:
        own = swarm.host.add_service(plain_spec("dockmin"))
        [own_task] = swarm.host.service_tasks(own)
        swarm.host.tasks[own_task]["Status"]["ContainerStatus"]["ContainerID"] = CANDIDATE
        [another] = swarm.host.service_tasks(swarm.host.add_service(plain_spec("other")))
        [silent] = swarm.host.service_tasks(swarm.host.add_service(plain_spec("silent")))
        del swarm.host.tasks[silent]["Status"]["ContainerStatus"]
        hints = {"invented": TASK, "anothers": another, "silent": silent}
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(MANAGER_REF, CANDIDATE, hints[named])

        assert present(found).swarm_service_id == own


class TestLargeTaskLists:
    @pytest.fixture
    def lists(self, swarm: SwarmRig, monkeypatch: pytest.MonkeyPatch) -> "TaskLists":
        """A manager with two services, each running a task on both nodes."""
        for name in ("dockmin", "other"):
            swarm.host.add_service(plain_spec(name, Mode={"Global": {}}))
        lists = TaskLists(swarm.host)
        monkeypatch.setattr(swarm.host, "_tasks", lists.serve)
        return lists

    @staticmethod
    def task_on(swarm: SwarmRig, node_id: str) -> dict[str, Any]:
        return next(task for task in swarm.host.tasks.values() if task["NodeID"] == node_id)

    async def test_a_list_too_large_to_read_whole_is_read_by_node_until_the_container_is_found(
        self, swarm: SwarmRig, lists: "TaskLists"
    ) -> None:
        own = self.task_on(swarm, MANAGER)
        lists.too_large = [set()]
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(
            MANAGER_REF, own["Status"]["ContainerStatus"]["ContainerID"], None
        )

        assert present(found).swarm_service_id == own["ServiceID"]
        assert lists.asked == [{}, {"node": [MANAGER]}]

    async def test_a_node_whose_own_list_is_too_large_is_read_by_service(
        self, swarm: SwarmRig, lists: "TaskLists"
    ) -> None:
        own = self.task_on(swarm, WORKER)
        lists.too_large = [set(), {"node"}]
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        found = await probe.find_task(
            MANAGER_REF, own["Status"]["ContainerStatus"]["ContainerID"], None
        )
        absent = await probe.find_task(MANAGER_REF, CANDIDATE, None)

        assert present(found).swarm_node_id == WORKER
        assert absent is None

    async def test_a_part_that_cannot_be_read_leaves_the_question_open(
        self, swarm: SwarmRig, lists: "TaskLists"
    ) -> None:
        lists.too_large = [set(), {"node"}, {"node", "service"}]
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)


class TestTasksWithoutAContainerId:
    @staticmethod
    def add_task(swarm: SwarmRig, name: str, state: str) -> dict[str, Any]:
        [task_id] = swarm.host.service_tasks(swarm.host.add_service(plain_spec(name)))
        task = swarm.host.tasks[task_id]
        task["Status"] = {"State": state}
        return task

    @pytest.mark.parametrize("state", ["assigned", "preparing", "starting", "running"])
    async def test_a_started_task_without_an_id_leaves_the_question_open_until_it_reports_one(
        self, swarm: SwarmRig, state: str
    ) -> None:
        task = self.add_task(swarm, "dockmin", state)
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)
        task["Status"]["ContainerStatus"] = {"ContainerID": CANDIDATE}
        found = await probe.find_task(MANAGER_REF, CANDIDATE, None)

        assert present(found).swarm_service_id == task["ServiceID"]

    async def test_a_task_not_yet_placed_on_a_node_does_not_hold_the_question_open(
        self, swarm: SwarmRig
    ) -> None:
        self.add_task(swarm, "other", "pending")
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)

        assert await probe.find_task(MANAGER_REF, CANDIDATE, None) is None

    async def test_a_task_that_appears_after_the_first_search_does_not_hold_the_question_open(
        self, swarm: SwarmRig
    ) -> None:
        first = self.add_task(swarm, "other", "preparing")
        probe = probe_of(swarm.database, swarm.runtime, swarm.engine)
        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)
        first["Status"] = {"State": "running", "ContainerStatus": {"ContainerID": SOMEONE_ELSE}}
        self.add_task(swarm, "later", "preparing")

        assert await probe.find_task(MANAGER_REF, CANDIDATE, None) is None

    async def test_a_task_stuck_without_an_id_stops_holding_the_question_open_after_the_limit(
        self, swarm: SwarmRig
    ) -> None:
        self.add_task(swarm, "stuck", "preparing")
        clock = [0.0]
        state = partial_runtime(database=swarm.database, auth=swarm.runtime, engine=swarm.engine)
        probe = EngineSelfProbe(
            session=state.session, hosts=host_clients_of(state), now=lambda: clock[0]
        )
        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)
        clock[0] = STUCK_FOR_SECONDS - 1
        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)
        clock[0] = STUCK_FOR_SECONDS

        assert await probe.find_task(MANAGER_REF, CANDIDATE, None) is None
        assert probe.unreported()

    async def test_a_look_the_manager_did_not_answer_starts_the_limit_again(
        self, swarm: SwarmRig
    ) -> None:
        self.add_task(swarm, "dockmin", "starting")
        clock = [0.0]
        state = partial_runtime(database=swarm.database, auth=swarm.runtime, engine=swarm.engine)
        probe = EngineSelfProbe(
            session=state.session, hosts=host_clients_of(state), now=lambda: clock[0]
        )
        await probe.environments()
        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)
        await probe.environments()
        clock[0] = STUCK_FOR_SECONDS
        await probe.environments()

        with pytest.raises(TasksUnsettled):
            await probe.find_task(MANAGER_REF, CANDIDATE, None)

        assert not probe.unreported()
