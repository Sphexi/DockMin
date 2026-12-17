"""Tests for app/services/swarm_stack_plan.py over a fake manager and a Compose that resolves."""

import json
import re
from typing import Any

import pytest
import yaml

from app.auth.errors import ResourceNotFound
from app.db.repositories.stack import StackRepository
from app.services import swarm_service_base
from app.services.access import ResourceKey
from app.services.environment_pass import EnvironmentPass
from app.services.stack_collisions import MANAGER_ONLY, REASON_PORT
from app.services.stack_deploy import PreexistingObjects, StackNameInUse, StackRejected, file_digest
from app.services.swarm_node_environments import AMBIGUOUS_REASON, NodeEnvironmentAmbiguous
from app.services.swarm_service_base import NODE_UNRESOLVED
from app.services.swarm_stack_plan import spec_differs
from app.services.swarm_stack_plan_checks import MODE_CHANGE
from tests.access_support import ADMIN, ENV_A, ENV_B, PEER, STANDARD, container_id, control
from tests.docker_engine.container_engine import Publish, swarm_network_id
from tests.docker_engine.swarm_engine import MANAGER, WORKER, ServicePort, plain_spec
from tests.environment_passes import passed
from tests.stack_support import Rig, form_variables
from tests.swarm_stack_support import (
    NAME,
    NAMESPACE_LABEL,
    PLAIN_IMAGE,
    SECRET_VALUE,
    SECRET_VARIABLE,
    StackDaemon,
    create_stack,
    deploy_stack,
    kept_secret_variables,
    reviewed_plan,
    seed_swarm_stack,
    shop_file,
    shop_variables,
    simple_file,
    swarm_services,
)

LABELS = {NAMESPACE_LABEL: NAME}
HELD_MODES = {
    "replicated": {"Replicated": {"Replicas": 1}},
    "global": {"Global": {}},
    "replicated-job": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}},
    "global-job": {"GlobalJob": {}},
}
MODE_CHANGES = [(old, new) for old in HELD_MODES for new in HELD_MODES if old != new]
JOB = "job"
FLOOR_SECRET = "postgres"
SHORT_SECRET = "ab12"
NUMERIC_SECRETS = {
    "COUNT": "977",
    "PORT": "9771",
    "SMALL": "0.977",
    "BYTES": "97700000",
    "FLAG": "true",
    "OFF": "false",
}
NUMERIC_FILE = """\
services:
  web:
    image: busybox:latest
    tty: ${FLAG}
    stdin_open: ${FLAG}
    init: ${FLAG}
    read_only: ${FLAG}
    stop_grace_period: ${COUNT}s
    oom_score_adj: ${COUNT}
    ports:
      - target: ${COUNT}
        published: ${COUNT}
      - "${PORT}:${PORT}/tcp"
    ulimits:
      nproc: ${COUNT}
      nofile:
        soft: ${COUNT}
        hard: ${COUNT}
    healthcheck:
      test: [CMD, x]
      disable: ${OFF}
      interval: ${COUNT}s
      timeout: ${COUNT}s
      start_period: ${COUNT}s
      start_interval: ${COUNT}s
      retries: ${COUNT}
    volumes:
      - type: tmpfs
        target: /t
        read_only: ${FLAG}
        tmpfs:
          size: ${BYTES}
          mode: ${COUNT}
      - type: volume
        target: /v
        volume:
          nocopy: ${FLAG}
      - type: bind
        source: /b
        target: /b
        bind:
          create_host_path: ${FLAG}
    configs:
      - source: cfg
        mode: ${COUNT}
    secrets:
      - source: sec
        mode: ${COUNT}
    deploy:
      replicas: ${COUNT}
      placement:
        max_replicas_per_node: ${COUNT}
      resources:
        limits:
          cpus: ${SMALL}
          memory: ${BYTES}
          pids: ${COUNT}
        reservations:
          cpus: ${SMALL}
          memory: ${BYTES}
          generic_resources:
            - discrete_resource_spec:
                kind: gpu
                value: ${COUNT}
      restart_policy:
        delay: ${COUNT}s
        window: ${COUNT}s
        max_attempts: ${COUNT}
      update_config: &rollout
        parallelism: ${COUNT}
        delay: ${COUNT}s
        monitor: ${COUNT}s
        max_failure_ratio: ${SMALL}
      rollback_config: *rollout
configs:
  cfg:
    content: x
secrets:
  sec:
    environment: BYTES
"""
OTHER_DIGEST = "sha256:" + "ab" * 32
MOVED_DIGEST = "sha256:" + "e" * 64
ADMIN_VARIABLES = shop_variables()
UNWRITABLE = {"stack": "You cannot change every object in this stack."}


def resolves_to(monkeypatch: pytest.MonkeyPatch, outcome: int | Exception | None) -> list[str]:
    asked: list[str] = []

    async def resolve(*args: Any) -> EnvironmentPass | None:
        asked.append(args[-1])
        if isinstance(outcome, Exception):
            raise outcome
        return None if outcome is None else passed(outcome)

    monkeypatch.setattr(swarm_service_base, "resolve_node_environment", resolve)
    return asked


def pinned_volume_file() -> str:
    data = yaml.safe_load(
        simple_file(deploy={"placement": {"constraints": [f"node.id == {WORKER}"]}})
    )
    data["services"]["web"]["volumes"] = [{"type": "volume", "source": "data", "target": "/d"}]
    data["volumes"] = {"data": {}}
    return text_of(data)


def planner_of(rig: Rig) -> Any:
    return rig.fresh().swarm_planner


def document(**sections: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(shop_file())
    data.update(sections)
    return data


def text_of(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data)


async def plan_of(rig: Rig, stack: Any, **kwargs: Any) -> Any:
    options = {"remove_orphans": False, **kwargs}
    return await planner_of(rig).deploy_plan(ADMIN, ENV_A, stack, **options)


async def rejection(call: Any) -> StackRejected:
    with pytest.raises(StackRejected) as raised:
        await call
    return raised.value


class TestFreshPlan:
    async def test_a_new_stack_creates_everything_and_pins_each_image_once(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)

        plan = await plan_of(swarm_stack_rig, stack)
        again = await plan_of(swarm_stack_rig, stack)

        assert plan.digest == again.digest
        assert {line.action for line in plan.lines} == {"create"}
        assert {(line.kind, line.name) for line in plan.lines if line.kind != "service"} == {
            ("network", "Shop_front"),
            ("network", "Shop_default"),
            ("config", plan.translation.files[0].name),
            ("secret", plan.translation.files[1].name),
        }
        assert all("@sha256:" in service.image for service in plan.services)
        assert plan.unpinned == ()

    async def test_a_reference_whose_digest_cannot_be_looked_up_is_planned_unpinned(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        stack_daemon.distribution_fails = True

        plan = await plan_of(swarm_stack_rig, stack)

        assert set(plan.unpinned) == {"busybox:latest"}
        assert all("@" not in service.image for service in plan.services)

    async def test_the_plan_digest_binds_the_image_targets_and_the_resolved_values(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        first = await plan_of(swarm_stack_rig, stack)

        stack_daemon.digest = OTHER_DIGEST
        moved = await plan_of(swarm_stack_rig, stack)

        assert first.digest != moved.digest

    async def test_the_plan_never_shows_a_secret_value_in_its_text(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)

        plan = await plan_of(swarm_stack_rig, stack)

        shown = repr(plan) + repr(plan.translation) + repr(plan.translation.files)
        assert SECRET_VALUE not in shown


class TestRedeployPlans:
    async def test_an_unchanged_file_plans_no_creation_or_removal_and_sends_no_service(
        self, swarm_stack_rig: Rig
    ) -> None:
        await create_stack(swarm_stack_rig)
        assert (await deploy_stack(swarm_stack_rig)).state == "succeeded"
        _, plan = await reviewed_plan(swarm_stack_rig)

        assert [line for line in plan.lines if line.action in ("create", "remove")] == []
        assert {line.action for line in plan.lines if line.kind == "service"} == {"unchanged"}
        assert not plan.image_moves

    async def test_a_changed_config_creates_the_new_one_and_removes_the_old_one_only(
        self, swarm_stack_rig: Rig
    ) -> None:
        await create_stack(swarm_stack_rig)
        await deploy_stack(swarm_stack_rig)
        await swarm_stack_rig.fresh().swarm_actions.update(
            ADMIN, ENV_A, NAME, variables=kept_secret_variables(config="config v2")
        )

        _, plan = await reviewed_plan(swarm_stack_rig)

        actions = {(line.action, line.kind) for line in plan.lines}
        assert ("create", "config") in actions and ("remove", "config") in actions
        assert ("create", "secret") not in actions and ("remove", "secret") not in actions

    async def test_a_secret_given_a_new_value_is_replaced_even_when_the_value_is_identical(
        self, swarm_stack_rig: Rig
    ) -> None:
        await create_stack(swarm_stack_rig)
        await deploy_stack(swarm_stack_rig)
        await swarm_stack_rig.fresh().swarm_actions.update(
            ADMIN, ENV_A, NAME, variables=shop_variables()
        )

        _, plan = await reviewed_plan(swarm_stack_rig)

        actions = {(line.action, line.kind) for line in plan.lines}
        assert ("create", "secret") in actions and ("remove", "secret") in actions
        assert ("create", "config") not in actions

    async def test_a_service_outside_the_file_is_kept_unless_removal_is_ticked(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        stack_daemon.add_service(plain_spec("Shop_old", Labels=LABELS))

        kept = await plan_of(swarm_stack_rig, stack)
        gone = await plan_of(swarm_stack_rig, stack, remove_orphans=True)

        assert any((line.action, line.name) == ("keep", "Shop_old") for line in kept.lines)
        assert any((line.action, line.name) == ("remove", "Shop_old") for line in gone.lines)
        assert kept.digest != gone.digest

    async def test_a_staying_service_with_an_unreadable_config_list_stops_the_plan(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        unreadable = {"ContainerSpec": {"Image": PLAIN_IMAGE, "Configs": 5}}
        stack_daemon.add_service(plain_spec("Shop_old", Labels=LABELS, TaskTemplate=unreadable))

        with pytest.raises(TypeError):
            await plan_of(swarm_stack_rig, stack)

    async def test_an_undeclared_network_a_staying_service_uses_is_kept(
        self, swarm_stack_rig: Rig
    ) -> None:
        await create_stack(swarm_stack_rig)
        await deploy_stack(swarm_stack_rig)
        await swarm_stack_rig.fresh().swarm_actions.update(
            ADMIN, ENV_A, NAME, compose_text=shop_file(api=False)
        )

        _, plan = await reviewed_plan(swarm_stack_rig)

        networks = [(x.action, x.name, x.detail) for x in plan.lines if x.kind == "network"]
        assert ("keep", "Shop_default", "used by a service that stays") in networks

    async def test_an_external_network_that_carries_the_namespace_label_is_never_removed(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        text = text_of(
            {
                "services": {"web": {"image": "busybox:latest", "networks": ["outside"]}},
                "networks": {"outside": {"external": True}},
            }
        )
        stack_daemon.add_network(
            "outside",
            5,
            "overlay",
            network_id=swarm_network_id(5),
            Scope="swarm",
            Attachable=True,
            Labels=LABELS,
        )
        stack = await seed_swarm_stack(swarm_stack_rig, text)

        plan = await plan_of(swarm_stack_rig, stack)

        assert [line for line in plan.lines if line.action == "remove"] == []

    async def test_an_adopted_namespace_replaces_its_cli_named_objects_on_the_first_redeploy(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack_daemon.add_config("Shop_cfg", b"config v1", LABELS)
        stack_daemon.add_service(plain_spec("Shop_web", Labels=LABELS))
        stack_daemon.add_network(
            "Shop_front", 3, "overlay", network_id=swarm_network_id(3), Scope="swarm", Labels=LABELS
        )
        stack = await seed_swarm_stack(swarm_stack_rig, origin="adopted")

        plan = await plan_of(swarm_stack_rig, stack)

        assert plan.adopted_first_redeploy
        assert any(
            (line.action, line.kind, line.name) == ("remove", "config", "Shop_cfg")
            for line in plan.lines
        )

    async def test_a_service_cannot_change_between_replicated_and_global_mode(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        service_id = stack_daemon.add_service(plain_spec("Shop_web", Labels=LABELS))
        stack_daemon.services[service_id]["Spec"]["Mode"] = {"Global": {}}

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert "services.web.deploy.mode" in failure.fields

    @pytest.mark.parametrize(("old", "new"), MODE_CHANGES)
    async def test_every_change_between_two_mode_types_is_refused_with_both_named(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon, old: str, new: str
    ) -> None:
        text = simple_file(deploy={"mode": new})
        stack = await seed_swarm_stack(swarm_stack_rig, text)
        service_id = stack_daemon.add_service(plain_spec("Shop_web", Labels=LABELS))
        stack_daemon.services[service_id]["Spec"]["Mode"] = HELD_MODES[old]

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.fields == {"services.web.deploy.mode": MODE_CHANGE.format(old=old, new=new)}


class TestJobsOnRedeploy:
    @staticmethod
    def job_file(command: str = "true") -> str:
        job = {
            "image": "busybox:latest",
            "command": [command],
            "deploy": {"mode": "replicated-job"},
        }
        web = {"image": "busybox:latest", "deploy": {"replicas": 1}}
        return text_of({"services": {JOB: job, "web": web}})

    async def test_an_unchanged_job_is_not_listed_and_a_changed_one_is(
        self, swarm_stack_rig: Rig
    ) -> None:
        rig = swarm_stack_rig
        await create_stack(rig, self.job_file(), [])
        assert (await deploy_stack(rig)).state == "succeeded"

        _, unchanged = await reviewed_plan(rig)
        await rig.fresh().swarm_actions.update(
            ADMIN, ENV_A, NAME, compose_text=self.job_file("false")
        )
        _, changed = await reviewed_plan(rig)

        assert unchanged.jobs_rerun == ()
        assert changed.jobs_rerun == (f"{NAME}_{JOB}",)
        assert [line.action for line in changed.lines if line.kind == "service"] == [
            "update",
            "unchanged",
        ]


class TestExistingObjects:
    async def test_a_network_that_exists_with_other_settings_is_refused(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        stack_daemon.add_network(
            "Shop_front",
            7,
            "overlay",
            network_id=swarm_network_id(7),
            Scope="swarm",
            Internal=True,
            Labels=LABELS,
        )

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "network_differs"
        assert list(failure.fields) == ["networks.front"]

    @pytest.mark.parametrize(
        ("stated", "differs"),
        [
            pytest.param({"driver": "custom-ipam"}, True, id="a-stated-ipam-driver-that-differs"),
            pytest.param({"driver": "default"}, False, id="a-stated-ipam-driver-that-matches"),
            pytest.param({}, False, id="an-unstated-ipam-driver"),
        ],
    )
    async def test_a_stated_ipam_driver_is_compared_with_the_one_the_network_holds(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon, stated: dict[str, str], differs: bool
    ) -> None:
        data = document()
        data["networks"] = {"front": {"ipam": stated}}
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data))
        stack_daemon.add_network(
            "Shop_front",
            7,
            "overlay",
            network_id=swarm_network_id(7),
            Scope="swarm",
            Labels=LABELS,
            IPAM={"Driver": "default", "Config": []},
        )

        if differs:
            failure = await rejection(plan_of(swarm_stack_rig, stack))
            assert failure.reason == "network_differs"
        else:
            assert await plan_of(swarm_stack_rig, stack)

    async def test_an_object_of_the_same_name_without_the_namespace_is_refused_by_name(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        stack_daemon.add_service(plain_spec("Shop_web", Labels={"other": "x"}))

        with pytest.raises(PreexistingObjects) as raised:
            await plan_of(swarm_stack_rig, stack)

        assert "Service Shop_web" in raised.value.objects

    async def test_a_config_whose_content_does_not_match_its_name_is_refused(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig)
        first = await plan_of(swarm_stack_rig, stack)
        config_name = first.translation.files[0].name
        stack_daemon.add_config(config_name, b"someone else's content", LABELS)

        with pytest.raises(PreexistingObjects) as raised:
            await plan_of(swarm_stack_rig, stack)

        assert f"Config {config_name}" in raised.value.objects

    async def test_a_name_held_by_an_object_of_another_namespace_cannot_be_created(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack_daemon.add_config("other", labels={NAMESPACE_LABEL: "taken"})

        with pytest.raises(StackNameInUse):
            await planner_of(swarm_stack_rig).validate(
                ADMIN, ENV_A, name="TAKEN", compose_text=shop_file(), variables=ADMIN_VARIABLES
            )


class TestSecretsInConfigs:
    @pytest.mark.parametrize(
        "service",
        [
            pytest.param({"command": ["run", SECRET_VALUE]}, id="command"),
            pytest.param({"labels": {"note": SECRET_VALUE}}, id="label"),
            pytest.param({"healthcheck": {"test": ["CMD", SECRET_VALUE]}}, id="health-check"),
        ],
    )
    async def test_a_secret_value_in_a_reader_visible_string_is_refused_without_echoing_it(
        self, swarm_stack_rig: Rig, service: dict[str, Any]
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig, simple_file(**service))

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "secret_in_config"
        assert SECRET_VALUE not in str(failure.fields)

    async def test_a_config_holding_a_secret_value_is_refused(self, swarm_stack_rig: Rig) -> None:
        data = document(configs={"cfg": {"content": f"pw={SECRET_VALUE}\n"}})
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data))

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "secret_in_config"
        assert SECRET_VALUE not in str(failure.fields)

    @pytest.mark.parametrize(
        ("service", "path"),
        [
            pytest.param({"image": f"{FLOOR_SECRET}:16"}, "image", id="image"),
            pytest.param({"labels": {"note": f"x-{FLOOR_SECRET}"}}, "labels", id="label-value"),
            pytest.param({"labels": {FLOOR_SECRET: "x"}}, "labels", id="label-key"),
            pytest.param({"command": ["run", FLOOR_SECRET]}, "command", id="command"),
            pytest.param({"sysctls": {f"net.{FLOOR_SECRET}": "1"}}, "sysctls", id="sysctl-key"),
            pytest.param(
                {"logging": {"driver": "local", "options": {FLOOR_SECRET: "1"}}},
                "logging",
                id="log-option-key",
            ),
            pytest.param({"extra_hosts": [f"{FLOOR_SECRET}=10.0.0.1"]}, "extra_hosts", id="host"),
        ],
    )
    async def test_a_secret_of_eight_characters_is_refused_in_every_string_the_file_writes(
        self, swarm_stack_rig: Rig, service: dict[str, Any], path: str
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig, simple_file(**service), secret=FLOOR_SECRET)

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "secret_in_config"
        assert list(failure.fields) == [f"services.web.{path}"]

    async def test_a_secret_of_eight_characters_in_a_config_is_refused(
        self, swarm_stack_rig: Rig
    ) -> None:
        data = document(configs={"cfg": {"content": f"user={FLOOR_SECRET}\n"}})
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), secret=FLOOR_SECRET)

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert list(failure.fields) == ["configs.cfg"]

    @pytest.mark.parametrize(
        ("section", "entry", "setting"),
        [
            pytest.param("networks", {"labels": {"a": FLOOR_SECRET}}, "labels", id="network-label"),
            pytest.param(
                "networks", {"labels": {FLOOR_SECRET: "a"}}, "labels", id="network-label-key"
            ),
            pytest.param(
                "networks", {"driver_opts": {"o": FLOOR_SECRET}}, "driver_opts", id="network-option"
            ),
            pytest.param(
                "networks", {"ipam": {"driver": FLOOR_SECRET}}, "ipam", id="network-addressing"
            ),
            pytest.param(
                "configs",
                {"content": "x", "labels": {"a": FLOOR_SECRET}},
                "labels",
                id="config-label",
            ),
            pytest.param(
                "secrets",
                {"environment": SECRET_VARIABLE, "labels": {"a": FLOOR_SECRET}},
                "labels",
                id="secret-label",
            ),
            pytest.param("secrets", {"driver": FLOOR_SECRET}, "driver", id="secret-driver"),
            pytest.param(
                "secrets",
                {"driver": "vault", "driver_opts": {"path": FLOOR_SECRET}},
                "driver_opts",
                id="secret-driver-option",
            ),
        ],
    )
    async def test_a_secret_value_in_a_setting_of_another_object_is_refused_at_the_setting(
        self, swarm_stack_rig: Rig, section: str, entry: dict[str, Any], setting: str
    ) -> None:
        data = {
            "services": {"web": {"image": PLAIN_IMAGE, section: ["obj"]}},
            section: {"obj": entry},
        }
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), secret=FLOOR_SECRET)

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "secret_in_config"
        assert list(failure.fields) == [f"{section}.obj.{setting}"]
        assert FLOOR_SECRET not in str(failure.fields)

    @pytest.mark.parametrize(
        "secret",
        [
            pytest.param("db", id="short-value-in-names-labels-and-a-config"),
            pytest.param("ContainerSpec", id="engine-field-name"),
            pytest.param("Attachable", id="network-attachable"),
            pytest.param("Internal", id="network-internal"),
            pytest.param("EnableIPv6", id="network-ipv6"),
            pytest.param("namespace", id="part-of-the-namespace-label"),
        ],
    )
    async def test_a_short_secret_or_one_found_only_in_a_generated_key_is_not_refused(
        self, swarm_stack_rig: Rig, secret: str
    ) -> None:
        data = {
            "services": {
                "db": {"image": PLAIN_IMAGE, "labels": {"db": "db"}, "configs": ["db"]},
            },
            "configs": {"db": {"content": "host=db\n"}},
        }
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), secret=secret)

        plan = await plan_of(swarm_stack_rig, stack)

        assert [service.item.name for service in plan.services] == [f"{NAME}_db"]

    async def test_a_short_secret_is_refused_by_name_outside_the_environment(
        self, swarm_stack_rig: Rig
    ) -> None:
        reference = f"${{{SECRET_VARIABLE}}}"
        data = document(configs={"cfg": {"content": f"pin={reference}"}})
        data["services"]["web"]["image"] = f"busybox:1{reference}"
        data["services"]["web"]["environment"] = {"PIN": reference}
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), secret=SHORT_SECRET)

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "invalid"
        assert set(failure.fields) == {"services.web.image", "configs.cfg.content"}

    async def test_secret_variables_may_set_every_number_and_flag_and_none_becomes_text(
        self, swarm_stack_rig: Rig
    ) -> None:
        variables = [(name, value, True) for name, value in NUMERIC_SECRETS.items()]
        await create_stack(swarm_stack_rig, NUMERIC_FILE, form_variables(*variables))

        _, plan = await reviewed_plan(swarm_stack_rig)

        [service] = plan.services
        strings = re.findall(r'"([^"]*)"', json.dumps(service.item.spec))
        shown = {text for text in strings for v in NUMERIC_SECRETS.values() if v in text}
        assert shown == set()

    async def test_an_empty_secret_variable_may_be_used_anywhere(
        self, swarm_stack_rig: Rig
    ) -> None:
        text = simple_file(image=f"{PLAIN_IMAGE}${{{SECRET_VARIABLE}}}")
        stack = await seed_swarm_stack(swarm_stack_rig, text, secret="")

        plan = await plan_of(swarm_stack_rig, stack)

        assert [service.item.image for service in plan.services] == [PLAIN_IMAGE]

    async def test_a_user_key_named_like_an_engine_field_is_still_searched(
        self, swarm_stack_rig: Rig
    ) -> None:
        text = simple_file(labels={"ContainerSpec": "x"})
        stack = await seed_swarm_stack(swarm_stack_rig, text, secret="ContainerSpec")

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert list(failure.fields) == ["services.web.labels"]

    async def test_a_secret_value_in_the_environment_is_allowed(self, swarm_stack_rig: Rig) -> None:
        text = simple_file(environment=[f"T={SECRET_VALUE}"])
        stack = await seed_swarm_stack(swarm_stack_rig, text)

        assert await plan_of(swarm_stack_rig, stack)


class TestStandardUserLayers:
    def hostile(self) -> str:
        data = document()
        data["services"]["web"]["cap_add"] = ["NET_ADMIN"]
        data["services"]["web"]["volumes"] = [
            {"type": "bind", "source": "/etc", "target": "/e", "bind": {}}
        ]
        return text_of(data)

    async def test_the_compose_scan_refuses_a_restricted_file_naming_every_path(
        self, swarm_stack_rig: Rig
    ) -> None:
        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                STANDARD, ENV_A, name="Mine", compose_text=self.hostile(), variables=ADMIN_VARIABLES
            )
        )

        assert failure.reason == "restricted"
        assert {"services.web.cap_add", "services.web.volumes[0].type"} <= set(failure.fields)

    async def test_the_backstop_over_the_final_specs_refuses_what_the_scan_missed(
        self, swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import app.services.swarm_stack_plan as module
        from app.services.stack_restrictions import StackScan

        monkeypatch.setattr(module, "scan", lambda project, **kw: StackScan((), (), (), (), {}))

        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                STANDARD, ENV_A, name="Mine", compose_text=self.hostile(), variables=ADMIN_VARIABLES
            )
        )

        assert failure.reason == "restricted"
        assert any("TaskTemplate" in message for message in failure.fields.values())

    async def test_an_administrator_is_not_refused_and_the_option_ids_are_recorded(
        self, swarm_stack_rig: Rig
    ) -> None:
        report = await planner_of(swarm_stack_rig).validate(
            ADMIN, ENV_A, name="Mine", compose_text=self.hostile(), variables=ADMIN_VARIABLES
        )

        assert set(report.restricted) >= {"cap_add", "bind_mount"}

    async def test_a_reserved_label_is_refused_for_everyone(self, swarm_stack_rig: Rig) -> None:
        text = simple_file(labels={NAMESPACE_LABEL: "evil"})

        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                ADMIN, ENV_A, name="Mine", compose_text=text, variables=[]
            )
        )

        assert failure.reason == "restricted"

    async def test_the_replica_ceiling_differs_by_role(self, swarm_stack_rig: Rig) -> None:
        text = simple_file(deploy={"replicas": 500})
        planner = planner_of(swarm_stack_rig)

        failure = await rejection(
            planner.validate(STANDARD, ENV_A, name="Mine", compose_text=text, variables=[])
        )
        accepted = await planner.validate(
            ADMIN, ENV_A, name="Mine", compose_text=text, variables=[]
        )

        assert "services.web.deploy.replicas" in failure.fields
        assert accepted is not None

    async def test_a_key_with_no_swarm_form_is_refused_for_an_administrator_with_its_path(
        self, swarm_stack_rig: Rig
    ) -> None:
        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                ADMIN,
                ENV_A,
                name="Mine",
                compose_text=simple_file(container_name="w"),
                variables=[],
            )
        )

        assert failure.reason == "refused_construct"
        assert "services.web.container_name" in failure.fields

    async def test_a_stored_file_reading_a_disclosing_variable_is_refused_before_a_plan_is_made(
        self, swarm_stack_rig: Rig
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig, simple_file(environment=["DOCKER_HOST"]))

        failure = await rejection(plan_of(swarm_stack_rig, stack))

        assert failure.reason == "refused_construct"
        assert failure.fields == {
            "compose_file": "`services.web.environment[0]`: "
            "the variable DOCKER_HOST is reserved and cannot be used in a stack."
        }

    async def test_external_objects_need_reach_and_an_administrator_resolves_them(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack_daemon.add_network("ext", 9, "overlay", network_id=swarm_network_id(9), Scope="swarm")
        stack_daemon.add_config("extcfg")
        stack_daemon.add_secret("extsec")
        data = {
            "services": {
                "api": {
                    "image": "busybox:latest",
                    "networks": ["outer"],
                    "configs": ["shared"],
                    "secrets": ["shared"],
                    "volumes": [{"type": "volume", "source": "data", "target": "/d"}],
                }
            },
            "networks": {"outer": {"external": True, "name": "ext"}},
            "configs": {"shared": {"external": True, "name": "extcfg"}},
            "secrets": {"shared": {"external": True, "name": "extsec"}},
            "volumes": {"data": {}},
        }
        planner = planner_of(swarm_stack_rig)

        failure = await rejection(
            planner.validate(STANDARD, ENV_A, name="Mine", compose_text=text_of(data), variables=[])
        )
        admin = await planner.validate(
            ADMIN, ENV_A, name="Mine", compose_text=text_of(data), variables=[]
        )

        assert failure.reason == "restricted"
        assert [service.name for service in admin.services] == ["api"]

    async def test_a_standard_owner_with_the_manager_pin_and_a_named_volume_is_not_restricted(
        self, swarm_stack_rig: Rig
    ) -> None:
        data = yaml.safe_load(
            simple_file(deploy={"placement": {"constraints": [f"node.id == {MANAGER}"]}})
        )
        data["services"]["web"]["volumes"] = [{"type": "volume", "source": "data", "target": "/d"}]
        data["volumes"] = {"data": {}}
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), owner=STANDARD.user_id)

        plan = await planner_of(swarm_stack_rig).deploy_plan(
            STANDARD, ENV_A, stack, remove_orphans=False
        )

        assert plan.restricted == ()

    async def test_a_named_volume_without_the_manager_pin_is_refused_for_a_standard_user(
        self, swarm_stack_rig: Rig
    ) -> None:
        data = yaml.safe_load(simple_file())
        data["services"]["web"]["volumes"] = [{"type": "volume", "source": "data", "target": "/d"}]
        data["volumes"] = {"data": {}}

        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                STANDARD, ENV_A, name="Mine", compose_text=text_of(data), variables=[]
            )
        )

        assert failure.reason == "restricted"

    async def test_a_pin_to_another_node_is_reached_through_its_environment_or_refused(
        self, swarm_stack_rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked = resolves_to(monkeypatch, ENV_B)
        resolved = await planner_of(swarm_stack_rig).validate(
            STANDARD, ENV_A, name="Mine", compose_text=pinned_volume_file(), variables=[]
        )
        resolves_to(monkeypatch, None)
        unresolved = await rejection(
            planner_of(swarm_stack_rig).validate(
                STANDARD, ENV_A, name="Mine", compose_text=pinned_volume_file(), variables=[]
            )
        )
        resolves_to(monkeypatch, NodeEnvironmentAmbiguous())
        ambiguous = await rejection(
            planner_of(swarm_stack_rig).validate(
                STANDARD, ENV_A, name="Mine", compose_text=pinned_volume_file(), variables=[]
            )
        )

        assert [service.name for service in resolved.services] == ["web"]
        assert asked == [WORKER]
        assert unresolved.reason == "restricted"
        assert NODE_UNRESOLVED in unresolved.fields.values()
        assert ambiguous.reason == AMBIGUOUS_REASON

    async def test_a_redeploy_that_moves_the_pin_rechecks_a_volume_the_service_already_mounts(
        self,
        swarm_stack_rig: Rig,
        stack_daemon: StackDaemon,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        resolves_to(monkeypatch, ENV_B)
        stack_daemon.add_volume("data")
        await control(
            swarm_stack_rig.access, ResourceKey(ENV_A, "volume", "data"), level="write", public=True
        )
        held = plain_spec("Shop_web", Labels=LABELS)
        held["TaskTemplate"]["Placement"] = {"Constraints": [f"node.id=={MANAGER}"]}
        held["TaskTemplate"]["ContainerSpec"]["Mounts"] = [
            {"Type": "volume", "Source": "data", "Target": "/d"}
        ]
        stack_daemon.add_service(held)
        data = yaml.safe_load(
            simple_file(deploy={"placement": {"constraints": [f"node.id == {WORKER}"]}})
        )
        data["services"]["web"]["volumes"] = [{"type": "volume", "source": "data", "target": "/d"}]
        data["volumes"] = {"data": {"external": True}}
        stack = await seed_swarm_stack(swarm_stack_rig, text_of(data), owner=STANDARD.user_id)

        failure = await rejection(
            planner_of(swarm_stack_rig).deploy_plan(STANDARD, ENV_A, stack, remove_orphans=False)
        )

        assert failure.reason == "restricted"
        assert any(path.startswith("services.web.volumes") for path in failure.fields)

    async def test_an_administrators_preexisting_volume_check_reads_the_node_environment(
        self,
        swarm_stack_rig: Rig,
        stack_daemon: StackDaemon,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        resolves_to(monkeypatch, ENV_B)
        stack = await seed_swarm_stack(swarm_stack_rig, pinned_volume_file())
        stack_daemon.add_volume(f"{NAME}_data")
        planner = planner_of(swarm_stack_rig)
        reached: list[int] = []
        original = planner._hosts.client

        async def spy(environment_id: int) -> Any:
            reached.append(environment_id)
            return await original(environment_id)

        monkeypatch.setattr(planner._hosts, "client", spy)

        with pytest.raises(PreexistingObjects) as raised:
            await planner.deploy_plan(ADMIN, ENV_A, stack, remove_orphans=False)

        assert f"Volume {NAME}_data" in raised.value.objects
        assert ENV_B in reached


class TestEveryMemberWritable:
    async def test_a_member_with_a_stricter_own_control_blocks_redeploy_and_remove(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig, owner=STANDARD.user_id)
        service_id = stack_daemon.add_service(plain_spec("Shop_extra", Labels=LABELS))
        access = swarm_stack_rig.access
        await control(access, ResourceKey(ENV_A, "service", service_id), administrators_only=True)
        planner = planner_of(swarm_stack_rig)

        redeploy = await rejection(
            planner.deploy_plan(STANDARD, ENV_A, stack, remove_orphans=False)
        )
        remove = await rejection(planner.remove_plan(STANDARD, ENV_A, stack))

        assert redeploy.fields == UNWRITABLE
        assert remove.fields == UNWRITABLE

    async def test_a_stack_with_every_member_writable_plans_for_its_owner(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack = await seed_swarm_stack(swarm_stack_rig, owner=STANDARD.user_id)
        stack_daemon.add_service(plain_spec("Shop_extra", Labels=LABELS))

        plan = await planner_of(swarm_stack_rig).remove_plan(STANDARD, ENV_A, stack)

        assert list(plan.members)

    async def test_someone_with_no_access_to_the_stack_finds_it_missing(
        self, swarm_stack_rig: Rig
    ) -> None:
        await seed_swarm_stack(swarm_stack_rig, owner=STANDARD.user_id)
        planner = planner_of(swarm_stack_rig)

        with pytest.raises(ResourceNotFound):
            await planner.require_stack(PEER, ENV_A, NAME, "read")
        with pytest.raises(ResourceNotFound):
            await planner.require_stack(STANDARD, ENV_A, "nothere", "read")


class TestValidationReport:
    async def test_validating_an_existing_stack_without_variables_keeps_the_stored_ones(
        self, swarm_stack_rig: Rig
    ) -> None:
        await seed_swarm_stack(swarm_stack_rig, owner=STANDARD.user_id)

        report = await planner_of(swarm_stack_rig).validate(
            STANDARD, ENV_A, name="shop", compose_text=shop_file(), variables=None, existing=True
        )

        assert [service.name for service in report.services] == ["api", "web"]

    async def test_adoption_needs_the_namespace_to_exist_and_accepts_it_in_any_case(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        stack_daemon.add_config("c", labels={NAMESPACE_LABEL: "taken"})
        planner = planner_of(swarm_stack_rig)

        missing = await rejection(
            planner.validate(
                ADMIN,
                ENV_A,
                name="Nowhere",
                compose_text=shop_file(),
                variables=ADMIN_VARIABLES,
                adopt=True,
            )
        )
        report = await planner.validate(
            ADMIN,
            ENV_A,
            name="taken",
            compose_text=shop_file(),
            variables=ADMIN_VARIABLES,
            adopt=True,
        )

        assert missing.fields
        assert report.compose_digest == file_digest(shop_file())

    async def test_a_dotted_name_is_refused_before_anything_is_read(
        self, swarm_stack_rig: Rig
    ) -> None:
        failure = await rejection(
            planner_of(swarm_stack_rig).validate(
                ADMIN, ENV_A, name="bad.name", compose_text=shop_file(), variables=ADMIN_VARIABLES
            )
        )

        assert "name" in failure.fields

    async def test_an_image_id_is_neither_looked_up_nor_pinned(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        text = simple_file(image="sha256:" + "a" * 64)

        report = await planner_of(swarm_stack_rig).validate(
            ADMIN, ENV_A, name="Mine", compose_text=text, variables=[], settle_credentials=True
        )

        assert report.images


async def test_a_stack_row_inserted_by_another_kind_is_not_a_swarm_stack(
    swarm_stack_rig: Rig,
) -> None:
    rig = swarm_stack_rig
    repository = StackRepository(rig.db, rig.registry.vault, rig.clock)
    await repository.insert(
        environment_id=ENV_A,
        name="plain",
        kind="compose",
        origin="created",
        project_directory=rig.compose.files.new_token(),
        compose_file=simple_file(),
        compose_file_digest=file_digest(simple_file()),
        created_by_user_id=None,
    )

    with pytest.raises(ResourceNotFound):
        await planner_of(rig).require_stack(ADMIN, ENV_A, "plain", "read")


class TestUpdateExemption:
    def file_with_external_network(self) -> str:
        return text_of(
            {
                "services": {"web": {"image": "busybox:latest", "networks": ["outer"]}},
                "networks": {"outer": {"external": True, "name": "ext"}},
            }
        )

    async def test_a_reference_the_stored_service_already_holds_is_exempt_from_the_reach_check(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        external_id = stack_daemon.add_network(
            "ext", 9, "overlay", network_id=swarm_network_id(9), Scope="swarm"
        )
        stack = await seed_swarm_stack(
            swarm_stack_rig, self.file_with_external_network(), owner=STANDARD.user_id
        )
        planner = planner_of(swarm_stack_rig)

        refused = await rejection(planner.deploy_plan(STANDARD, ENV_A, stack, remove_orphans=False))
        stack_daemon.add_service(
            plain_spec(
                "Shop_web",
                Labels=LABELS,
                TaskTemplate={
                    "ContainerSpec": {"Image": "busybox:latest"},
                    "Networks": [{"Target": external_id}],
                },
            )
        )
        allowed = await planner.deploy_plan(STANDARD, ENV_A, stack, remove_orphans=False)

        assert refused.reason == "restricted"
        assert [line.action for line in allowed.lines if line.kind == "service"] == ["update"]


PORT = 8080
HOST_PORT = 9000
OTHER_INGRESS = 9100
OTHER_HOST_MODE = 9200
PORTS_FIELD = "services.web.ports"
PUBLISHED_BY_OTHER = f"Port {PORT}/tcp on every address is already published by the service other."


def host_mode(port: int) -> dict[str, Any]:
    return {"target": 80, "published": port, "mode": "host"}


class TestCollisionChecks:
    async def test_an_ingress_port_another_service_holds_refuses_and_the_stacks_own_do_not(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        rig = swarm_stack_rig
        await seed_swarm_stack(rig)
        other = stack_daemon.published_service("other", [ServicePort(PORT)])
        arguments: dict[str, Any] = {
            "name": NAME,
            "compose_text": simple_file(ports=[f"{PORT}:80"]),
            "variables": ADMIN_VARIABLES,
            "existing": True,
        }

        refused = await rejection(
            planner_of(rig).validate(ADMIN, ENV_A, check_collisions=True, **arguments)
        )
        unchecked = await planner_of(rig).validate(ADMIN, ENV_A, **arguments)
        del stack_daemon.services[other]
        stack_daemon.published_service(
            "Shop_web", [ServicePort(PORT)], labels={NAMESPACE_LABEL: NAME.upper()}
        )
        own = await planner_of(rig).validate(ADMIN, ENV_A, check_collisions=True, **arguments)

        assert refused.reason == REASON_PORT
        assert refused.fields == {PORTS_FIELD: PUBLISHED_BY_OTHER}
        assert str(refused) == f"Service web publishes tcp port {PORT} that is already published."
        assert unchecked.warnings == () and own.warnings == ()

    async def test_host_mode_ports_are_checked_against_ingress_ports_and_the_managers_containers(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        rig = swarm_stack_rig
        await seed_swarm_stack(rig)
        stack_daemon.add(container_id(1), "batch", publishes=[Publish(HOST_PORT)])
        stack_daemon.published_service("other", [ServicePort(OTHER_INGRESS)])
        stack_daemon.published_service("sidecar", [ServicePort(OTHER_HOST_MODE, mode="host")])

        async def check(*ports: dict[str, Any]) -> Any:
            return await planner_of(rig).validate(
                ADMIN,
                ENV_A,
                name=NAME,
                compose_text=simple_file(ports=list(ports)),
                variables=ADMIN_VARIABLES,
                existing=True,
                check_collisions=True,
            )

        on_the_manager = await check(host_mode(HOST_PORT))
        against_ingress = await rejection(check(host_mode(OTHER_INGRESS)))
        against_host_mode = await check(host_mode(OTHER_HOST_MODE))
        ingress_against_host_mode = await rejection(
            check({"target": 80, "published": OTHER_HOST_MODE})
        )

        assert on_the_manager.warnings == (
            MANAGER_ONLY,
            f"Service web: port {HOST_PORT}/tcp on every address is published on the manager by "
            "the container batch. This conflicts if a task of the service is placed there.",
        )
        assert against_ingress.reason == REASON_PORT
        assert against_host_mode.warnings == (MANAGER_ONLY,)
        assert ingress_against_host_mode.reason == REASON_PORT

    async def test_a_standard_user_sees_another_service_and_a_manager_container_only_generically(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        rig = swarm_stack_rig
        hidden = stack_daemon.published_service("other", [ServicePort(PORT)])
        stack_daemon.add(container_id(1), "batch", publishes=[Publish(HOST_PORT)])
        await control(rig.access, ResourceKey(ENV_A, "service", hidden), administrators_only=True)
        await control(
            rig.access, ResourceKey(ENV_A, "container", container_id(1)), administrators_only=True
        )

        refused = await rejection(
            planner_of(rig).validate(
                STANDARD,
                ENV_A,
                name="Mine",
                compose_text=simple_file(ports=[f"{PORT}:80"]),
                variables=[],
                check_collisions=True,
            )
        )
        warned = await planner_of(rig).validate(
            STANDARD,
            ENV_A,
            name="Mine",
            compose_text=simple_file(ports=[host_mode(HOST_PORT)]),
            variables=[],
            check_collisions=True,
        )

        assert refused.fields == {
            PORTS_FIELD: f"Port {PORT}/tcp on every address is already published by "
            "another service."
        }
        assert warned.warnings == (
            MANAGER_ONLY,
            "Service web: a container you cannot see on the manager publishes a port that "
            "overlaps the host-mode ports this service publishes.",
        )

    async def test_the_redeploy_confirmation_refuses_a_held_port_and_warns_about_the_manager(
        self, swarm_stack_rig: Rig, stack_daemon: StackDaemon
    ) -> None:
        rig = swarm_stack_rig
        web = {"ports": [f"{PORT}:80", host_mode(HOST_PORT)]}
        await create_stack(
            rig, text_of({"services": {"web": {"image": "busybox:latest", **web}}}), []
        )
        await deploy_stack(rig)
        stack_daemon.add(container_id(1), "batch", publishes=[Publish(HOST_PORT)])
        taken = stack_daemon.published_service("other", [ServicePort(PORT)])

        refused = await rejection(
            swarm_services(rig).stacks.redeploy_confirmation(
                ADMIN, ENV_A, NAME, check_collisions=True
            )
        )
        del stack_daemon.services[taken]
        review = await swarm_services(rig).stacks.redeploy_confirmation(
            ADMIN, ENV_A, NAME, check_collisions=True
        )
        plain = await swarm_services(rig).stacks.redeploy_confirmation(ADMIN, ENV_A, NAME)

        assert refused.fields == {PORTS_FIELD: PUBLISHED_BY_OTHER}
        assert refused.warnings[0] == MANAGER_ONLY
        assert review.warnings[0] == MANAGER_ONLY and len(review.warnings) == 2
        assert plain.warnings == ()


SECOND = 1_000_000_000
ENGINE_DELAY = 5 * SECOND
UPDATE_DEFAULTS = {
    "Parallelism": 1,
    "FailureAction": "pause",
    "Monitor": ENGINE_DELAY,
    "MaxFailureRatio": 0,
    "Order": "stop-first",
}


def policy_spec(**changes: Any) -> dict[str, Any]:
    return {
        "Name": "web",
        "TaskTemplate": {"ContainerSpec": {"Image": "busybox:1"}},
        "Mode": {"ReplicatedJob": {"MaxConcurrent": 1, "TotalCompletions": 1}},
        **changes,
    }


def with_policy(spec: dict[str, Any], **policy: Any) -> dict[str, Any]:
    spec["TaskTemplate"]["RestartPolicy"] = policy
    return spec


class TestEngineFilledPolicyDefaults:
    def test_a_partial_restart_policy_does_not_differ_from_the_engines_filled_one(self) -> None:
        sent = with_policy(policy_spec(), Condition="any")
        held = with_policy(policy_spec(), Condition="any", Delay=ENGINE_DELAY, MaxAttempts=0)

        assert not spec_differs(sent, held, {})

    def test_partial_update_and_rollback_configs_do_not_differ_from_the_filled_ones(self) -> None:
        sent = policy_spec(UpdateConfig={"Order": "stop-first"}, RollbackConfig={"Parallelism": 1})
        held = policy_spec(UpdateConfig=UPDATE_DEFAULTS, RollbackConfig=UPDATE_DEFAULTS)

        assert not spec_differs(sent, held, {})

    def test_a_spec_with_no_policy_does_not_differ_from_one_with_the_defaults_filled(self) -> None:
        held = with_policy(policy_spec(), Condition="any", Delay=ENGINE_DELAY, MaxAttempts=0)

        assert not spec_differs(policy_spec(), held, {})

    def test_a_held_value_other_than_the_default_still_counts(self) -> None:
        sent = with_policy(policy_spec(), Condition="any")
        held = with_policy(policy_spec(), Condition="any", Delay=2 * ENGINE_DELAY, MaxAttempts=0)
        moved = policy_spec(UpdateConfig={**UPDATE_DEFAULTS, "Parallelism": 2})

        assert spec_differs(sent, held, {})
        assert spec_differs(policy_spec(), moved, {})

    def test_a_held_part_of_the_wrong_type_differs_from_one_left_out(self) -> None:
        held = policy_spec(UpdateConfig=3)

        assert spec_differs(policy_spec(), held, {})
