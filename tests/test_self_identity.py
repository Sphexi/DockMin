"""Which container dockmin runs in: /proc parsing, protection checks and the background resolver."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from app.self_identity import (
    MOUNTINFO_FILE,
    NOT_CONTAINERISED,
    Candidate,
    ContainerFacts,
    EnvironmentRef,
    HomeEnvironment,
    SelfIdentity,
    SelfIdentityResolver,
    container_id_from_cgroup,
    container_id_from_mountinfo,
    find_candidate,
)

CONTAINER = "a1" * 32
OTHER_CONTAINER = "b2" * 32
HOSTNAME = CONTAINER[:12]
LOCAL = EnvironmentRef(1, "unix_socket")
REMOTE = EnvironmentRef(2, "tcp_tls")
SWARM_REMOTE = EnvironmentRef(3, "tcp_tls", is_swarm=True)
SERVICE_ID = "s" * 25
NODE_ID = "n" * 25
TASK_ID = "t" * 25
HOST_FILES = ("/etc/hostname", "/etc/hosts", "/etc/resolv.conf")
FIRST_RETRY_SECONDS = 5.0
RETRY_CEILING_SECONDS = 300.0
BACKOFF_UNTIL_CEILING = [5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 300.0, 300.0]


def mount_line(root: str, mount_point: str) -> str:
    return f"2001 1990 8:1 {root} {mount_point} rw,relatime master:1 - ext4 /dev/sda1 rw"


def container_mounts(container_id: str, data_root: str = "/var/lib/docker") -> str:
    files = {
        "/etc/hostname": "hostname",
        "/etc/hosts": "hosts",
        "/etc/resolv.conf": "resolv.conf",
    }
    return "\n".join(
        mount_line(f"{data_root}/containers/{container_id}/{name}", mount_point)
        for mount_point, name in files.items()
    )


class TestMountinfo:
    def test_the_id_is_read_from_the_roots_of_the_three_host_files(self) -> None:
        text = container_mounts(CONTAINER)

        assert container_id_from_mountinfo(text) == CONTAINER

    def test_the_id_is_found_with_a_private_cgroup_namespace_and_a_custom_data_root(self) -> None:
        text = container_mounts(CONTAINER, data_root="/mnt/volumes/docker-data")

        assert container_id_from_mountinfo(text) == CONTAINER

    def test_escaped_characters_in_a_path_are_decoded_before_matching(self) -> None:
        text = container_mounts(CONTAINER, data_root="/srv/docker\\040data")

        assert container_id_from_mountinfo(text) == CONTAINER

    def test_other_mounts_and_short_lines_are_ignored(self) -> None:
        text = "\n".join(
            [
                "malformed",
                mount_line("/", "/"),
                mount_line(f"/var/lib/docker/containers/{OTHER_CONTAINER}/hostname", "/srv/other"),
                container_mounts(CONTAINER),
            ]
        )

        assert container_id_from_mountinfo(text) == CONTAINER

    def test_files_that_name_different_containers_give_no_id(self) -> None:
        text = "\n".join(
            [
                mount_line(f"/var/lib/docker/containers/{CONTAINER}/hostname", "/etc/hostname"),
                mount_line(f"/var/lib/docker/containers/{OTHER_CONTAINER}/hosts", "/etc/hosts"),
            ]
        )

        assert container_id_from_mountinfo(text) is None

    def test_a_host_file_mounted_over_from_elsewhere_is_not_counted(self) -> None:
        text = "\n".join(
            [
                mount_line(f"/var/lib/docker/containers/{OTHER_CONTAINER}/hostname", HOST_FILES[0]),
                mount_line("/srv/custom-hostname", HOST_FILES[0]),
                mount_line(f"/var/lib/docker/containers/{CONTAINER}/hosts", HOST_FILES[1]),
            ]
        )

        assert container_id_from_mountinfo(text) == CONTAINER

    def test_a_short_id_is_not_an_id(self) -> None:
        text = mount_line(f"/var/lib/docker/containers/{CONTAINER[:12]}/hostname", HOST_FILES[0])

        assert container_id_from_mountinfo(text) is None


class TestCgroup:
    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(f"0::/system.slice/docker-{CONTAINER}.scope\n", id="v2-systemd-scope"),
            pytest.param(f"0::/docker/{CONTAINER}\n", id="v2-cgroupfs"),
            pytest.param(
                f"12:memory:/docker/{CONTAINER}\n11:cpu,cpuacct:/docker/{CONTAINER}\n",
                id="v1-every-controller-agrees",
            ),
            pytest.param(
                f"1:name=systemd:/kubepods/burstable/pod0123/{CONTAINER}\n", id="v1-nested-path"
            ),
        ],
    )
    def test_the_single_id_named_by_the_paths_is_returned(self, text: str) -> None:
        assert container_id_from_cgroup(text) == CONTAINER

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("0::/\n", id="v2-private-namespace"),
            pytest.param("", id="empty"),
            pytest.param(f"0::/docker/{CONTAINER[:63]}\n", id="id-one-digit-short"),
            pytest.param(
                f"12:memory:/docker/{CONTAINER}\n11:cpu:/docker/{OTHER_CONTAINER}\n",
                id="controllers-disagree",
            ),
        ],
    )
    def test_no_id_is_returned_when_none_or_several_are_named(self, text: str) -> None:
        assert container_id_from_cgroup(text) is None


class TestFindCandidate:
    def test_mounts_win_over_the_cgroup(self) -> None:
        candidate = find_candidate(container_mounts(CONTAINER), f"0::/docker/{OTHER_CONTAINER}\n")

        assert candidate == Candidate(CONTAINER, "mountinfo")

    def test_the_cgroup_is_used_when_the_mounts_name_nothing(self) -> None:
        candidate = find_candidate(mount_line("/", "/"), f"0::/docker/{CONTAINER}\n")

        assert candidate == Candidate(CONTAINER, "cgroup")

    def test_no_candidate_is_found_outside_a_container(self) -> None:
        assert find_candidate(mount_line("/", "/"), "0::/\n") is None


class TestProtection:
    @pytest.fixture
    def identity(self) -> SelfIdentity:
        return SelfIdentity(
            container_id=CONTAINER,
            source="mountinfo",
            verified=(HomeEnvironment(1, "unix_socket", "dockmin"),),
            volumes={1: frozenset({"dockmin-data"})},
            compose_project={1: "dockmin-stack"},
            swarm_service={1: SERVICE_ID},
            swarm_node={1: NODE_ID},
            restartable_via=1,
            read={
                1: EnvironmentRef(1, "unix_socket", is_swarm=True),
                2: EnvironmentRef(2, "tcp_tls", is_swarm=True),
            },
        )

    def test_the_container_id_is_protected_in_every_environment(
        self, identity: SelfIdentity
    ) -> None:
        assert identity.protects_container(CONTAINER)
        assert not identity.protects_container(OTHER_CONTAINER)

    @pytest.mark.parametrize(
        ("environment_id", "protected"), [(1, True), (2, False)], ids=["home", "elsewhere"]
    )
    def test_a_volume_is_protected_only_in_a_home_environment(
        self, identity: SelfIdentity, environment_id: int, protected: bool
    ) -> None:
        assert identity.protects_volume(environment_id, "dockmin-data") is protected

    def test_an_unlisted_volume_is_not_protected(self, identity: SelfIdentity) -> None:
        assert not identity.protects_volume(1, "other-data")

    @pytest.mark.parametrize("name", ["dockmin-stack", "Dockmin-Stack", "DOCKMIN-STACK"])
    def test_a_stack_name_is_compared_without_regard_to_case(
        self, identity: SelfIdentity, name: str
    ) -> None:
        assert identity.protects_stack(1, name)

    def test_a_stack_is_protected_only_in_a_home_environment(self, identity: SelfIdentity) -> None:
        assert not identity.protects_stack(2, "dockmin-stack")
        assert not identity.protects_stack(1, "other-stack")

    def test_a_service_and_a_node_are_protected_only_in_a_home_environment(
        self, identity: SelfIdentity
    ) -> None:
        assert identity.protects_service(1, SERVICE_ID)
        assert not identity.protects_service(2, SERVICE_ID)
        assert not identity.protects_service(1, "x" * 25)
        assert identity.protects_node(1, NODE_ID)
        assert not identity.protects_node(2, NODE_ID)

    def test_home_environments_are_the_verified_ones(self, identity: SelfIdentity) -> None:
        assert identity.is_home(1)
        assert not identity.is_home(2)

    def test_an_identity_with_no_container_protects_nothing(self) -> None:
        assert not NOT_CONTAINERISED.containerised
        assert not NOT_CONTAINERISED.protects_container(CONTAINER)
        assert not NOT_CONTAINERISED.protects_volume(1, "dockmin-data")
        assert not NOT_CONTAINERISED.protects_stack(1, "dockmin-stack")
        assert not NOT_CONTAINERISED.protects_service(1, SERVICE_ID)
        assert not NOT_CONTAINERISED.protects_node(1, NODE_ID)

    @pytest.mark.parametrize(
        ("identity", "incomplete"),
        [
            pytest.param(SelfIdentity(CONTAINER, "mountinfo"), False, id="clean"),
            pytest.param(SelfIdentity(CONTAINER, "mountinfo", unreadable=(2,)), True, id="unread"),
            pytest.param(
                SelfIdentity(CONTAINER, "mountinfo", listing_failed=True), True, id="no-listing"
            ),
        ],
    )
    def test_an_identity_is_incomplete_when_an_environment_or_the_listing_failed(
        self, identity: SelfIdentity, incomplete: bool
    ) -> None:
        assert identity.incomplete is incomplete


class ScriptedProbe:
    """Answers the resolver from a table; an Exception value is raised for that environment."""

    def __init__(self, refs: Sequence[EnvironmentRef]) -> None:
        self.refs = list(refs)
        self.answers: dict[int, ContainerFacts | Exception | None] = {}
        self.listing_error: Exception | None = None
        self.tasks: dict[int, ContainerFacts | Exception | asyncio.Event | None] = {}
        self.named_tasks: dict[int, ContainerFacts] = {}
        self.searches: list[tuple[int, str | None]] = []
        self.task_unreported = False

    async def environments(self) -> Sequence[EnvironmentRef]:
        if self.listing_error is not None:
            raise self.listing_error
        return self.refs

    async def inspect(self, ref: EnvironmentRef, container_id: str) -> ContainerFacts | None:
        answer = self.answers.get(ref.environment_id)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def find_task(
        self, ref: EnvironmentRef, container_id: str, task_id: str | None
    ) -> ContainerFacts | None:
        self.searches.append((ref.environment_id, task_id))
        if task_id is not None and ref.environment_id in self.named_tasks:
            return self.named_tasks[ref.environment_id]
        answer = self.tasks.get(ref.environment_id)
        if isinstance(answer, asyncio.Event):
            await answer.wait()
            return None
        if isinstance(answer, Exception):
            raise answer
        return answer

    def unreported(self) -> bool:
        return self.task_unreported


class Sleeper:
    """Stands in for asyncio.sleep: records each delay, then returns at once or never."""

    def __init__(self, *, block: bool = False) -> None:
        self.delays: list[float] = []
        self.entered = asyncio.Event()
        self.after: Callable[[int], None] | None = None
        self._block = block

    async def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)
        self.entered.set()
        if self.after is not None:
            self.after(len(self.delays))
        if self._block:
            await asyncio.Event().wait()
        await asyncio.sleep(0)


def facts(
    container_id: str = CONTAINER,
    *,
    name: str = "dockmin",
    hostname: str | None = HOSTNAME,
    volumes: frozenset[str] = frozenset(),
    compose_project: str | None = None,
    swarm_service_id: str | None = None,
    swarm_node_id: str | None = None,
    mount_sources: frozenset[str] = frozenset(),
    swarm_task_id: str | None = None,
) -> ContainerFacts:
    return ContainerFacts(
        container_id,
        name,
        hostname,
        volumes,
        compose_project,
        swarm_service_id,
        swarm_node_id,
        mount_sources,
        swarm_task_id=swarm_task_id,
    )


def reader(mountinfo: str, cgroup: str = "0::/\n") -> Callable[[Path], Awaitable[str]]:
    async def read(path: Path) -> str:
        return mountinfo if path == MOUNTINFO_FILE else cgroup

    return read


async def until(condition: Callable[[], bool]) -> None:
    for _ in range(1000):
        if condition():
            return
        await asyncio.sleep(0)
    raise AssertionError("the condition never held")


async def idle() -> None:
    """Let every task that is ready run until it waits."""
    for _ in range(50):
        await asyncio.sleep(0)


class BrokenProc:
    """A /proc reader that fails until it is repaired."""

    def __init__(self) -> None:
        self.broken = True

    def repair(self) -> None:
        self.broken = False

    async def read(self, path: Path) -> str:
        if self.broken:
            raise OSError("proc unreadable")
        return container_mounts(CONTAINER)


class Harness:
    def __init__(
        self,
        probe: ScriptedProbe,
        sleeper: Sleeper,
        *,
        timeout: float = 8.0,
        now: Callable[[], float] = lambda: 0.0,
    ) -> None:
        self.probe = probe
        self.sleeper = sleeper
        self.published: list[SelfIdentity] = []
        self.resolver = SelfIdentityResolver(
            probe=probe,
            publish=self.published.append,
            read=reader(container_mounts(CONTAINER)),
            hostname=lambda: HOSTNAME,
            timeout=timeout,
            sleep=sleeper,
            now=now,
        )

    async def settled(self, sleeps: int) -> None:
        """Run the background retry until it has slept this often and the identity is complete."""
        await until(
            lambda: (
                len(self.sleeper.delays) >= sleeps
                and self.resolver.current.containerised
                and not self.resolver.current.incomplete
            )
        )


@pytest.fixture
def probe() -> ScriptedProbe:
    return ScriptedProbe([LOCAL, REMOTE])


@pytest.fixture
def sleeper() -> Sleeper:
    return Sleeper()


@pytest.fixture
def harness(probe: ScriptedProbe, sleeper: Sleeper) -> Harness:
    return Harness(probe, sleeper)


def other_tasks() -> list[asyncio.Task[object]]:
    return [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]


class TestResolution:
    async def test_an_environment_holding_the_exact_id_is_a_home_and_the_identity_is_published(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(volumes=frozenset({"data"}), compose_project="Dockmin")}

        identity = await harness.resolver.resolve()

        assert identity.container_id == CONTAINER
        assert identity.source == "mountinfo"
        assert identity.verified == (HomeEnvironment(1, "unix_socket", "dockmin"),)
        assert identity.volumes == {1: frozenset({"data"})}
        assert identity.compose_project == {1: "dockmin"}
        assert harness.published == [identity]
        assert harness.resolver.current is identity

    async def test_the_sources_of_a_homes_mounts_protect_the_paths_that_hold_or_lie_in_them(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(mount_sources=frozenset({"/srv/dockmin/data"}))}

        identity = await harness.resolver.resolve()

        assert identity.mount_sources == {1: frozenset({"/srv/dockmin/data"})}
        assert identity.protects_path(1, "/srv/dockmin/data")
        assert identity.protects_path(1, "/srv/dockmin")
        assert identity.protects_path(1, "/srv/dockmin/data/inner")
        assert not identity.protects_path(1, "/srv/dockmin-other")
        assert not identity.protects_path(2, "/srv/dockmin/data")

    async def test_a_home_with_no_bind_mounts_records_an_empty_list_and_protects_nothing(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts()}

        identity = await harness.resolver.resolve()

        assert identity.mount_sources == {1: frozenset()}
        assert not identity.mounts_unknown(1)
        assert not identity.protects_path(1, "/srv/dockmin/data")

    async def test_a_home_that_recorded_no_mount_list_protects_every_path(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: replace(facts(), mount_sources=None)}

        identity = await harness.resolver.resolve()

        assert identity.mounts_unknown(1)
        assert identity.protects_path(1, "/srv/anything")

    async def test_a_reply_for_a_different_id_is_not_a_home(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(OTHER_CONTAINER)}

        identity = await harness.resolver.resolve()

        assert identity.containerised
        assert identity.verified == ()
        assert identity.restartable_via is None

    @pytest.mark.parametrize(
        ("hostname", "is_home"),
        [(HOSTNAME, True), ("another-host", False), (None, True)],
        ids=["matches", "differs", "task-has-none"],
    )
    async def test_the_hostname_must_agree_when_the_environment_reports_one(
        self, harness: Harness, probe: ScriptedProbe, hostname: str | None, is_home: bool
    ) -> None:
        probe.answers = {1: facts(hostname=hostname)}

        identity = await harness.resolver.resolve()

        assert identity.is_home(1) is is_home

    async def test_the_local_socket_comes_first_and_is_where_a_restart_goes(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.refs = [REMOTE, LOCAL]
        probe.answers = {1: facts(), 2: facts()}

        identity = await harness.resolver.resolve()

        assert [home.environment_id for home in identity.verified] == [1, 2]
        assert identity.restartable_via == 1

    async def test_verification_through_a_remote_environment_alone_gives_no_restart_route(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {2: facts()}

        identity = await harness.resolver.resolve()

        assert identity.is_home(2)
        assert identity.restartable_via is None

    async def test_a_swarm_task_match_records_the_service_and_the_node(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.refs = [SWARM_REMOTE]
        probe.answers = {
            3: facts(hostname=None, swarm_service_id=SERVICE_ID, swarm_node_id=NODE_ID)
        }

        identity = await harness.resolver.resolve()

        assert identity.protects_service(3, SERVICE_ID)
        assert identity.protects_node(3, NODE_ID)

    async def test_no_candidate_in_proc_publishes_an_identity_with_no_container(
        self, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        published: list[SelfIdentity] = []
        resolver = SelfIdentityResolver(
            probe=probe,
            publish=published.append,
            read=reader(mount_line("/", "/")),
            sleep=sleeper,
        )

        identity = await resolver.resolve()

        assert identity == NOT_CONTAINERISED
        assert published == [NOT_CONTAINERISED]


class TestUnreadableEnvironments:
    async def test_an_environment_that_cannot_be_read_is_listed_and_the_identity_is_incomplete(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(), 2: OSError("down")}

        identity = await harness.resolver.resolve()

        assert identity.unreadable == (2,)
        assert identity.incomplete

    async def test_an_environment_that_becomes_unreadable_keeps_the_state_from_before(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(volumes=frozenset({"data"}), compose_project="dockmin")}
        await harness.resolver.resolve()
        probe.answers = {1: OSError("down")}

        identity = await harness.resolver.resolve()

        assert identity.is_home(1)
        assert identity.protects_volume(1, "data")
        assert identity.protects_stack(1, "dockmin")
        assert identity.restartable_via == 1
        assert not identity.incomplete

    async def test_a_home_that_becomes_unreadable_still_tells_its_own_service_from_another(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.refs = [replace(LOCAL, is_swarm=True)]
        probe.answers = {1: facts(swarm_service_id=SERVICE_ID, swarm_node_id=NODE_ID)}
        await harness.resolver.resolve()
        probe.answers = {1: OSError("down")}

        identity = await harness.resolver.resolve()

        assert not identity.swarm_unknown(1)
        assert identity.protects_service(1, SERVICE_ID)
        assert not identity.protects_service(1, "another-service")

    async def test_a_failed_listing_keeps_the_earlier_homes_and_marks_the_listing_failed(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(volumes=frozenset({"data"}))}
        await harness.resolver.resolve()
        probe.listing_error = OSError("database locked")

        identity = await harness.resolver.resolve()

        assert identity.protects_volume(1, "data")
        assert identity.listing_failed
        assert identity.incomplete

    async def test_a_failed_listing_with_no_earlier_identity_still_names_the_container(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.listing_error = OSError("database locked")

        identity = await harness.resolver.resolve()

        assert identity.container_id == CONTAINER
        assert identity.verified == ()
        assert identity.listing_failed


class TestSwarmRecord:
    @pytest.fixture
    def probe(self) -> ScriptedProbe:
        return ScriptedProbe([SWARM_REMOTE])

    @staticmethod
    def stop_answering(probe: ScriptedProbe) -> None:
        probe.answers = {3: OSError("down")}

    @staticmethod
    def stop_listing(probe: ScriptedProbe) -> None:
        probe.listing_error = OSError("database locked")

    @pytest.mark.parametrize("fail", [stop_answering, stop_listing])
    async def test_a_manager_read_before_stays_known_through_a_failure_at_the_same_address(
        self, harness: Harness, probe: ScriptedProbe, fail: Callable[[ScriptedProbe], None]
    ) -> None:
        await harness.resolver.resolve()
        fail(probe)

        identity = await harness.resolver.resolve()

        assert not identity.swarm_unknown(3)
        assert identity.mounts_unknown(3)
        assert identity.incomplete

    @pytest.mark.parametrize(
        "moved",
        [
            replace(SWARM_REMOTE, address="tcp://elsewhere:2376"),
            replace(SWARM_REMOTE, connection_kind="unix_socket"),
        ],
        ids=["address", "kind"],
    )
    @pytest.mark.parametrize("answer", [None, facts(swarm_service_id=SERVICE_ID)])
    async def test_a_manager_that_fails_at_a_new_address_is_unknown_and_asked_again(
        self,
        harness: Harness,
        probe: ScriptedProbe,
        moved: EnvironmentRef,
        answer: ContainerFacts | None,
    ) -> None:
        probe.answers = {3: answer}
        await harness.resolver.resolve()
        probe.refs = [moved]
        self.stop_answering(probe)

        identity = await harness.resolver.resolve()

        assert identity.swarm_unknown(3)
        assert identity.unreadable == (3,)

    async def test_an_environment_that_became_a_manager_is_unknown_until_read_as_one(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.refs = [replace(SWARM_REMOTE, is_swarm=False)]
        probe.answers = {3: facts()}
        before = await harness.resolver.resolve()
        probe.refs = [SWARM_REMOTE]
        self.stop_answering(probe)
        failed = await harness.resolver.resolve()
        probe.answers = {3: facts()}

        after = await harness.resolver.resolve()

        assert before.swarm_unknown(3)
        assert failed.swarm_unknown(3) and failed.incomplete
        assert not after.swarm_unknown(3)

    async def test_a_replaced_connection_is_unknown_at_once_and_known_after_the_next_look(
        self, harness: Harness
    ) -> None:
        await harness.resolver.resolve()

        harness.resolver.forget(3)
        forgotten = harness.published[-1]
        after = await harness.resolver.resolve()

        assert forgotten.swarm_unknown(3) and forgotten.mounts_unknown(3)
        assert not after.swarm_unknown(3)

    async def test_a_look_in_flight_when_the_connection_is_replaced_does_not_restore_the_record(
        self, harness: Harness, probe: ScriptedProbe, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def replaced_meanwhile(
            ref: EnvironmentRef, container_id: str
        ) -> ContainerFacts | None:
            harness.resolver.forget(ref.environment_id)
            return None

        monkeypatch.setattr(probe, "inspect", replaced_meanwhile)

        identity = await harness.resolver.resolve()

        assert identity.swarm_unknown(3)
        assert identity.incomplete

    async def test_an_environment_added_after_the_last_look_is_unknown(
        self, harness: Harness
    ) -> None:
        identity = await harness.resolver.resolve()

        assert identity.swarm_unknown(4)
        assert identity.mounts_unknown(4)


class TestTaskSearch:
    @pytest.fixture
    def probe(self) -> ScriptedProbe:
        return ScriptedProbe([LOCAL, SWARM_REMOTE])

    async def test_a_container_its_host_knows_as_no_task_settles_a_manager_that_cannot_answer(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(swarm_task_id="")}
        probe.tasks = {3: OSError("tasks unreadable")}

        identity = await harness.resolver.resolve()

        assert not identity.swarm_unknown(3)
        assert not identity.is_home(3) and not identity.incomplete

    async def test_a_manager_that_did_not_answer_for_the_container_itself_stays_unknown(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        probe.answers = {1: facts(swarm_task_id=""), 3: OSError("down")}

        identity = await harness.resolver.resolve()

        assert identity.swarm_unknown(3) and identity.unreadable == (3,)

    async def test_a_manager_whose_search_failed_is_asked_about_the_task_the_local_socket_names(
        self, harness: Harness, probe: ScriptedProbe
    ) -> None:
        own = facts(swarm_service_id=SERVICE_ID, swarm_node_id=NODE_ID, swarm_task_id=TASK_ID)
        probe.answers = {1: own}
        probe.tasks = {3: OSError("tasks unreadable")}
        probe.named_tasks = {3: replace(own, hostname=None, swarm_task_id=None)}

        harness.resolver.request()
        await harness.settled(sleeps=0)

        identity = harness.resolver.current
        assert probe.searches == [(3, None), (3, TASK_ID)]
        assert identity.protects_service(3, SERVICE_ID) and identity.protects_node(3, NODE_ID)
        assert not identity.swarm_unknown(3)

    @pytest.mark.parametrize("claimed", ["", TASK_ID], ids=["no-task", "a-task"])
    async def test_what_a_remote_host_says_of_the_containers_task_settles_no_other_manager(
        self, probe: ScriptedProbe, claimed: str
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.refs = [REMOTE, SWARM_REMOTE]
        probe.answers = {2: facts(swarm_task_id=claimed)}
        probe.tasks = {3: OSError("tasks unreadable")}

        harness.resolver.request()
        await until(lambda: len(sleeper.delays) == 1)

        assert harness.resolver.current.swarm_unknown(3)
        assert probe.searches == [(3, None)]
        await harness.resolver.aclose()

    async def test_a_task_the_local_socket_named_is_forgotten_when_it_no_longer_reports_it(
        self, probe: ScriptedProbe
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.answers = {1: facts(swarm_task_id=TASK_ID)}
        probe.tasks = {3: OSError("tasks unreadable")}
        harness.resolver.request()
        await until(lambda: len(sleeper.delays) == 1)
        probe.answers = {}
        probe.searches.clear()

        harness.resolver.request()
        await until(lambda: len(sleeper.delays) == 2)

        assert probe.searches == [(3, None)]
        await harness.resolver.aclose()

    @pytest.mark.parametrize(
        ("reports_after", "looks"), [(2, 2), (99, 5)], ids=["reports", "stuck"]
    )
    async def test_a_manager_settled_despite_an_unreported_task_is_looked_at_again_a_few_times(
        self,
        harness: Harness,
        probe: ScriptedProbe,
        sleeper: Sleeper,
        reports_after: int,
        looks: int,
    ) -> None:
        probe.task_unreported = True
        sleeper.after = lambda count: setattr(probe, "task_unreported", count < reports_after)

        harness.resolver.request()
        await until(lambda: other_tasks() == [])

        assert sleeper.delays == [RETRY_CEILING_SECONDS] * looks
        assert len(harness.published) == 1 + looks

    async def test_an_unreported_task_is_not_waited_for_when_the_container_is_no_swarm_task(
        self, harness: Harness, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        probe.answers = {1: facts(swarm_task_id="")}
        probe.task_unreported = True

        harness.resolver.request()
        await until(lambda: other_tasks() == [])

        assert sleeper.delays == []

    async def test_a_search_cut_short_at_start_is_finished_by_the_background_retry(
        self, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        answered = asyncio.Event()
        harness = Harness(probe, sleeper, timeout=0)
        probe.refs = [SWARM_REMOTE]
        probe.tasks = {3: answered}
        started = await harness.resolver.resolve()

        harness.resolver.watch()
        await until(lambda: len(harness.published) == 2 and len(probe.searches) == 3)
        answered.set()
        await harness.settled(sleeps=1)

        assert started.swarm_unknown(3)
        assert sleeper.delays == [FIRST_RETRY_SECONDS]
        assert not harness.resolver.current.swarm_unknown(3)

    async def test_a_request_abandons_a_long_search_and_looks_again_at_once(
        self, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        harness = Harness(probe, sleeper, timeout=0)
        probe.refs = [SWARM_REMOTE]
        probe.tasks = {3: asyncio.Event()}
        harness.resolver.request()
        await until(lambda: len(probe.searches) == 2)
        probe.refs = []

        harness.resolver.request()
        await harness.settled(sleeps=0)

        assert sleeper.delays == []
        assert harness.resolver.current.read == {}


class TestRecovery:
    async def test_an_unread_environment_that_answers_again_is_read_without_waiting_out_the_retry(
        self, probe: ScriptedProbe
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.refs = [SWARM_REMOTE]
        probe.answers = {3: OSError("down")}
        harness.resolver.request()
        await sleeper.entered.wait()
        probe.answers = {}

        harness.resolver.recovered(3)
        await harness.settled(sleeps=1)

        assert not harness.resolver.current.swarm_unknown(3)

    async def test_an_environment_already_read_is_not_read_again_when_it_recovers(
        self, harness: Harness
    ) -> None:
        await harness.resolver.resolve()

        harness.resolver.recovered(1)

        assert other_tasks() == []

    async def test_a_host_that_comes_and_goes_asks_for_one_look_a_minute(
        self, probe: ScriptedProbe
    ) -> None:
        clock = [0.0]
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper, now=lambda: clock[0])
        probe.answers = {2: OSError("down")}
        await harness.resolver.resolve()
        harness.resolver.recovered(2)
        await until(lambda: len(sleeper.delays) == 1)
        looks = len(harness.published)

        clock[0] = 59.0
        harness.resolver.recovered(2)
        await idle()
        within = len(harness.published)
        clock[0] = 60.0
        harness.resolver.recovered(2)
        await until(lambda: len(sleeper.delays) == 2)

        assert within == looks
        assert len(harness.published) == looks + 1
        await harness.resolver.aclose()


class TestBackgroundRetry:
    async def test_an_incomplete_identity_is_retried_with_a_doubling_delay_up_to_the_ceiling(
        self, harness: Harness, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        probe.answers = {1: facts(), 2: OSError("down")}
        sleeper.after = lambda count: probe.answers.update({2: None}) if count == 8 else None

        harness.resolver.request()
        await harness.settled(sleeps=len(BACKOFF_UNTIL_CEILING))

        assert sleeper.delays == BACKOFF_UNTIL_CEILING
        assert not harness.resolver.current.incomplete

    async def test_the_delay_starts_again_at_the_first_step_after_a_clean_resolution(
        self, harness: Harness, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        probe.answers = {2: OSError("down")}
        sleeper.after = lambda count: probe.answers.update({2: None}) if count == 2 else None
        harness.resolver.request()
        await harness.settled(sleeps=2)
        probe.answers = {2: OSError("down")}
        sleeper.after = lambda count: probe.answers.update({2: None}) if count == 4 else None

        harness.resolver.request()
        await harness.settled(sleeps=4)

        assert sleeper.delays == [5.0, 10.0, 5.0, 10.0]

    async def test_a_request_while_a_retry_sleeps_wakes_it_and_resolves_at_once(
        self, probe: ScriptedProbe
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.answers = {2: OSError("down")}
        harness.resolver.request()
        await sleeper.entered.wait()
        probe.answers = {2: None}

        harness.resolver.request()
        await harness.settled(sleeps=1)

        assert sleeper.delays == [FIRST_RETRY_SECONDS]
        assert not harness.resolver.current.incomplete

    async def test_watch_waits_before_its_first_attempt_and_only_while_incomplete(
        self, probe: ScriptedProbe
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.answers = {2: OSError("down")}
        await harness.resolver.resolve()
        attempts_before = len(harness.published)

        harness.resolver.watch()
        await sleeper.entered.wait()

        assert len(harness.published) == attempts_before
        assert sleeper.delays == [FIRST_RETRY_SECONDS]
        await harness.resolver.aclose()

    async def test_watch_does_nothing_when_the_identity_is_complete(
        self, harness: Harness, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        probe.answers = {1: facts()}
        await harness.resolver.resolve()

        harness.resolver.watch()

        assert other_tasks() == []
        assert sleeper.delays == []

    async def test_closing_cancels_a_sleeping_retry_and_later_requests_start_nothing(
        self, probe: ScriptedProbe
    ) -> None:
        sleeper = Sleeper(block=True)
        harness = Harness(probe, sleeper)
        probe.answers = {2: OSError("down")}
        harness.resolver.request()
        await sleeper.entered.wait()

        await harness.resolver.aclose()
        harness.resolver.request()
        harness.resolver.watch()

        assert other_tasks() == []

    async def test_a_resolution_that_raises_is_retried_rather_than_ending_the_loop(
        self, probe: ScriptedProbe, sleeper: Sleeper
    ) -> None:
        proc = BrokenProc()
        probe.answers = {1: facts()}
        sleeper.after = lambda count: proc.repair()
        resolver = SelfIdentityResolver(
            probe=probe,
            publish=lambda identity: None,
            read=proc.read,
            hostname=lambda: HOSTNAME,
            sleep=sleeper,
        )

        resolver.request()
        await until(lambda: resolver.current.containerised)

        assert sleeper.delays == [FIRST_RETRY_SECONDS]
        assert resolver.current.is_home(1)


HOME = HomeEnvironment(1, "unix_socket", "dockmin")
READ = {
    1: EnvironmentRef(1, "unix_socket", is_swarm=True),
    2: EnvironmentRef(2, "tcp_tls", is_swarm=True),
}
AS_STANDALONE = {1: EnvironmentRef(1, "unix_socket")}


@pytest.mark.parametrize(
    ("identity", "environment_id", "unknown"),
    [
        (SelfIdentity(), 1, False),
        (SelfIdentity(container_id=CONTAINER, listing_failed=True), 1, True),
        (SelfIdentity(container_id=CONTAINER, unreadable=(1,)), 1, True),
        (SelfIdentity(container_id=CONTAINER, unreadable=(1,), read=READ), 1, True),
        (SelfIdentity(container_id=CONTAINER, listing_failed=True, read=READ), 2, True),
        (SelfIdentity(container_id=CONTAINER, unreadable=(1,), read=READ), 2, False),
        (SelfIdentity(container_id=CONTAINER, verified=(HOME,), read=READ), 1, True),
        (SelfIdentity(container_id=CONTAINER, verified=(HOME,), read=READ), 2, False),
        (SelfIdentity(container_id=CONTAINER), 2, True),
        (
            SelfIdentity(
                container_id=CONTAINER,
                verified=(HOME,),
                mount_sources={1: frozenset({"/srv"})},
                read=READ,
            ),
            1,
            False,
        ),
    ],
)
def test_the_mounts_are_unknown_only_where_the_identity_cannot_say_what_the_container_mounts(
    identity: SelfIdentity, environment_id: int, unknown: bool
) -> None:
    assert identity.mounts_unknown(environment_id) is unknown


@pytest.mark.parametrize(
    ("identity", "environment_id", "unknown"),
    [
        pytest.param(SelfIdentity(), 1, False, id="not-containerised"),
        pytest.param(SelfIdentity(container_id=CONTAINER), 1, True, id="never-read"),
        pytest.param(
            SelfIdentity(container_id=CONTAINER, read=AS_STANDALONE), 1, True, id="not-as-a-manager"
        ),
        pytest.param(SelfIdentity(container_id=CONTAINER, read=READ), 1, False, id="read"),
        pytest.param(
            SelfIdentity(container_id=CONTAINER, read=READ, unreadable=(1,)),
            1,
            False,
            id="read-earlier-and-silent-since",
        ),
        pytest.param(
            SelfIdentity(container_id=CONTAINER, read=READ, listing_failed=True),
            1,
            False,
            id="read-earlier-and-not-listed-since",
        ),
        pytest.param(
            SelfIdentity(container_id=CONTAINER, read=READ, swarm_node={1: NODE_ID}),
            1,
            True,
            id="task-without-a-service",
        ),
        pytest.param(
            SelfIdentity(container_id=CONTAINER, read=READ, swarm_service={1: SERVICE_ID}),
            1,
            True,
            id="task-without-a-node",
        ),
    ],
)
def test_every_swarm_target_is_protected_exactly_while_the_own_service_and_node_are_unknown(
    identity: SelfIdentity, environment_id: int, unknown: bool
) -> None:
    assert identity.swarm_unknown(environment_id) is unknown
    assert identity.protects_service(environment_id, "another-service") is unknown
    assert identity.protects_node(environment_id, "another-node") is unknown
    assert not identity.protects_stack(environment_id, "another-project")


DATA_SOURCE = "/srv/dockmin-data"


def data_identity() -> SelfIdentity:
    return SelfIdentity(
        container_id=CONTAINER,
        verified=(HOME,),
        mount_sources={1: frozenset({DATA_SOURCE, "/srv//other/./mount"})},
        read=READ,
    )


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/srv//dockmin-data", id="repeated-slash"),
        pytest.param("/srv/./dockmin-data/", id="dot-component-and-trailing-slash"),
        pytest.param("//srv/dockmin-data/inner", id="leading-double-slash-below"),
        pytest.param("/srv/x/../dockmin-data", id="parent-component"),
        pytest.param("/srv/dockmin-data/../../etc", id="parent-component-leaving"),
        pytest.param("srv/dockmin-data", id="relative-path-is-read-from-the-root"),
        pytest.param("/srv/other/mount/deeper", id="below-a-source-spelled-unclean"),
        pytest.param("/srv", id="above-a-source"),
        pytest.param("/", id="the-root"),
        pytest.param("/srv/dockmin\x00-data", id="control-character"),
    ],
)
def test_a_path_spelled_around_a_mount_source_is_still_protected(path: str) -> None:
    assert data_identity().protects_path(1, path)


@pytest.mark.parametrize(
    "path",
    [
        "/srv/dockmin-data-other",
        "/srv2/dockmin-data",
        "10.0.0.5:/exports/dockmin-data",
        ":/export",
        "//10.0.0.5/share",
    ],
)
def test_a_path_that_is_not_a_mount_source_or_inside_one_is_not_protected(path: str) -> None:
    assert not data_identity().protects_path(1, path)
