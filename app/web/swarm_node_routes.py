"""Swarm node and task pages."""

from collections.abc import Mapping
from typing import Annotated

from fastapi import Query, Request
from fastapi.responses import HTMLResponse, Response

from app.auth.dependencies import CurrentUser
from app.auth.errors import SelfProtected, ValidationFailed
from app.auth.principal import Principal
from app.services.swarm import NODE_REFUSALS, NodeDetail
from app.web.identifiers import PathId
from app.web.object_pages import (
    FORM_ROW,
    ROW_CAP,
    Failure,
    Field,
    page_response,
    problem_page,
    query_of,
    read_form,
    redirect,
    row_count,
    unavailable_page,
)
from app.web.origins import RequestOrigin
from app.web.swarm_routes import (
    ACTION_ERRORS,
    UNAVAILABLE,
    NodeId,
    TaskId,
    failure_of,
    notice_flash,
    service_detail_href,
    swarm_path,
    swarm_router,
    version_of,
)
from app.wiring.providers.hosts import Swarm
from app.wiring.swarm import SwarmServices

router = swarm_router()

NODE_ACTION_ERRORS = (SelfProtected, *ACTION_ERRORS)
LABEL_FORM_FIELDS = frozenset({"stage", "rows", "expected_version", "expected_labels"})


@router.get("/tasks/{task_id}", response_class=HTMLResponse, name="environment_swarm_task_detail")
async def task_detail(
    task_id: TaskId, request: Request, swarm: Swarm, actor: CurrentUser, environment_id: PathId
) -> Response:
    """Show one task; it is visible exactly when its service is."""
    try:
        detail = await swarm.queries.task(actor, environment_id, task_id)
    except UNAVAILABLE as unavailable:
        return unavailable_page(
            request,
            "Task",
            unavailable,
            swarm_path(request, "overview", environment_id=environment_id),
            "Back to Swarm",
            region=None,
        )
    return page_response(
        request,
        "swarm/tasks/detail.html",
        {
            "detail": detail,
            "service_href": (
                f"{service_detail_href(request, environment_id, detail.service_id)}?tab=tasks"
            ),
        },
    )


@router.get("/nodes", response_class=HTMLResponse, name="environment_swarm_node_list")
async def list_nodes(
    request: Request, swarm: Swarm, actor: CurrentUser, environment_id: PathId
) -> Response:
    """List the nodes of the cluster; administrators only."""
    try:
        nodes = await swarm.queries.nodes(actor, environment_id)
    except UNAVAILABLE as unavailable:
        return unavailable_page(
            request,
            "Nodes",
            unavailable,
            swarm_path(request, "overview", environment_id=environment_id),
            "Back to Swarm",
            region=None,
        )
    return page_response(request, "swarm/nodes/list.html", {"nodes": nodes})


@router.get(
    "/nodes/{node_id}",
    response_class=HTMLResponse,
    name="environment_swarm_node_detail",
    dependencies=[RequestOrigin],
)
async def node_detail(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
) -> Response:
    """Show one node and the tasks placed on it; administrators only."""
    try:
        detail = await swarm.queries.node(actor, environment_id, node_id)
    except UNAVAILABLE as unavailable:
        return unavailable_page(
            request,
            "Node",
            unavailable,
            swarm_path(request, "node_list", environment_id=environment_id),
            "Back to nodes",
            region=None,
        )
    row = detail.row
    refusal = (
        "node_is_manager"
        if row.role == "manager"
        else "node_not_down"
        if row.state != "down"
        else None
    )
    return page_response(
        request,
        "swarm/nodes/detail.html",
        {
            "detail": detail,
            "remove_refusal": None if refusal is None else NODE_REFUSALS[refusal][1],
        },
    )


def _node_failure(error: Exception, swarm: SwarmServices, actor: Principal) -> Failure:
    if isinstance(error, SelfProtected):
        return Failure(409, "This node is protected", str(error))
    return failure_of(error, swarm, actor)


def _node_problem(
    request: Request,
    swarm: SwarmServices,
    actor: Principal,
    error: Exception,
    environment_id: int,
    node_id: str,
    review_href: str | None,
    heading: str = "Change node availability",
) -> Response:
    return problem_page(
        request,
        heading=heading,
        failure=_node_failure(error, swarm, actor),
        back_href=swarm_path(
            request, "node_detail", environment_id=environment_id, node_id=node_id
        ),
        back_label="Back to the node",
        review_href=review_href,
        region=None,
    )


@router.get(
    "/nodes/{node_id}/availability",
    response_class=HTMLResponse,
    name="environment_swarm_node_availability",
)
async def availability_confirm(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
    availability: Annotated[str, Query(max_length=16)] = "",
) -> Response:
    """Name the running tasks a change of availability moves; administrators only."""
    try:
        impact = await swarm.queries.availability_impact(
            actor, environment_id, node_id, availability
        )
    except ACTION_ERRORS as error:
        return _node_problem(request, swarm, actor, error, environment_id, node_id, None)
    return page_response(
        request,
        "swarm/nodes/availability_confirm.html",
        {
            "impact": impact,
            "detail_href": swarm_path(
                request, "node_detail", environment_id=environment_id, node_id=node_id
            ),
            "run_href": swarm_path(
                request, "node_availability_run", environment_id=environment_id, node_id=node_id
            ),
        },
    )


@router.post(
    "/nodes/{node_id}/availability",
    response_class=HTMLResponse,
    name="environment_swarm_node_availability_run",
)
async def run_availability(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
    availability: Field = "",
    expected_version: Field = "",
    expected_availability: Field = "",
) -> Response:
    """Change the availability of the node that was reviewed."""
    try:
        changed = await swarm.nodes.set_availability(
            actor,
            environment_id,
            node_id,
            availability=availability,
            expected_version=version_of(expected_version, "node"),
            expected_availability=expected_availability,
        )
    except ACTION_ERRORS as error:
        return _node_problem(
            request,
            swarm,
            actor,
            error,
            environment_id,
            node_id,
            swarm_path(request, "node_availability", environment_id=environment_id, node_id=node_id)
            + f"?{query_of('availability', availability)}",
        )
    notice = "availability_unchanged" if changed.unchanged else "availability_changed"
    return redirect(
        request,
        swarm_path(request, "node_detail", environment_id=environment_id, node_id=node_id),
        [notice_flash(notice)],
    )


def _detail_href(request: Request, environment_id: int, node_id: str) -> str:
    return swarm_path(request, "node_detail", environment_id=environment_id, node_id=node_id)


@router.get(
    "/nodes/{node_id}/role",
    response_class=HTMLResponse,
    name="environment_swarm_node_role",
)
async def role_confirm(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
    role: Annotated[str, Query(max_length=16)] = "",
) -> Response:
    """State what a promotion or demotion does to the managers; administrators only."""
    try:
        impact = await swarm.queries.role_impact(actor, environment_id, node_id, role)
    except ACTION_ERRORS as error:
        return _node_problem(
            request, swarm, actor, error, environment_id, node_id, None, "Change node role"
        )
    return page_response(
        request,
        "swarm/nodes/role_confirm.html",
        {
            "impact": impact,
            "detail_href": _detail_href(request, environment_id, node_id),
            "run_href": swarm_path(
                request, "node_role_run", environment_id=environment_id, node_id=node_id
            ),
        },
    )


@router.post(
    "/nodes/{node_id}/role",
    response_class=HTMLResponse,
    name="environment_swarm_node_role_run",
)
async def run_role(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
    role: Field = "",
    expected_version: Field = "",
    expected_role: Field = "",
) -> Response:
    """Change the role of the node that was reviewed."""
    try:
        changed = await swarm.nodes.set_role(
            actor,
            environment_id,
            node_id,
            role=role,
            expected_version=version_of(expected_version, "node"),
            expected_role=expected_role,
        )
    except NODE_ACTION_ERRORS as error:
        return _node_problem(
            request,
            swarm,
            actor,
            error,
            environment_id,
            node_id,
            swarm_path(request, "node_role", environment_id=environment_id, node_id=node_id)
            + f"?{query_of('role', role)}",
            "Change node role",
        )
    notice = "role_unchanged" if changed.unchanged else "role_changed"
    return redirect(request, _detail_href(request, environment_id, node_id), [notice_flash(notice)])


def _labels_page(
    request: Request,
    detail: NodeDetail,
    values: Mapping[str, str],
    errors: Mapping[str, str],
    *,
    adding: bool = False,
    status_code: int = 200,
) -> Response:
    environment_id, node_id = detail.environment_id, detail.row.id
    return page_response(
        request,
        "swarm/nodes/labels_edit.html",
        {
            "detail": detail,
            "values": values,
            "errors": errors,
            "label_count": row_count(values, "label", add=adding),
            "row_cap": ROW_CAP,
            "post_href": swarm_path(
                request, "node_labels", environment_id=environment_id, node_id=node_id
            ),
            "detail_href": _detail_href(request, environment_id, node_id),
        },
        status_code,
    )


@router.get(
    "/nodes/{node_id}/labels",
    response_class=HTMLResponse,
    name="environment_swarm_node_labels",
)
async def labels_edit(
    node_id: NodeId, request: Request, swarm: Swarm, actor: CurrentUser, environment_id: PathId
) -> Response:
    """Show the label editor with the labels the node has; administrators only."""
    try:
        detail = await swarm.queries.node(actor, environment_id, node_id)
    except UNAVAILABLE as unavailable:
        return unavailable_page(
            request,
            "Node",
            unavailable,
            swarm_path(request, "node_list", environment_id=environment_id),
            "Back to nodes",
            region=None,
        )
    values: dict[str, str] = {}
    for index, label in enumerate(detail.labels):
        values[f"label-{index}-key"] = label.key
        values[f"label-{index}-value"] = label.value
    return _labels_page(request, detail, values, {})


@router.post(
    "/nodes/{node_id}/labels",
    response_class=HTMLResponse,
    name="environment_swarm_node_labels_run",
)
async def labels_submit(
    node_id: NodeId, request: Request, swarm: Swarm, actor: CurrentUser, environment_id: PathId
) -> Response:
    """Review the edited labels, add rows to the editor, or apply the reviewed labels."""
    values = await read_form(request, LABEL_FORM_FIELDS)
    stage = values.get("stage", "")
    if stage == "apply":
        return await _apply_labels(request, swarm, actor, environment_id, node_id, values)
    try:
        detail = await swarm.queries.node(actor, environment_id, node_id)
    except UNAVAILABLE as unavailable:
        return unavailable_page(
            request,
            "Node",
            unavailable,
            swarm_path(request, "node_list", environment_id=environment_id),
            "Back to nodes",
            region=None,
        )
    if values.get("rows") == "label":
        return _labels_page(request, detail, values, {}, adding=True)
    try:
        impact = await swarm.queries.labels_impact(actor, environment_id, node_id, values)
    except ValidationFailed as invalid:
        return _labels_page(request, detail, values, invalid.fields, status_code=400)
    except ACTION_ERRORS as error:
        return _node_problem(
            request, swarm, actor, error, environment_id, node_id, None, "Edit node labels"
        )
    carried = [(key, value) for key, value in values.items() if FORM_ROW.fullmatch(key)]
    return page_response(
        request,
        "swarm/nodes/labels_confirm.html",
        {
            "impact": impact,
            "carried": carried,
            "edit_href": swarm_path(
                request, "node_labels", environment_id=environment_id, node_id=node_id
            ),
            "detail_href": _detail_href(request, environment_id, node_id),
            "run_href": swarm_path(
                request, "node_labels_run", environment_id=environment_id, node_id=node_id
            ),
        },
    )


async def _apply_labels(
    request: Request,
    swarm: SwarmServices,
    actor: Principal,
    environment_id: int,
    node_id: str,
    values: Mapping[str, str],
) -> Response:
    try:
        changed = await swarm.nodes.set_labels(
            actor,
            environment_id,
            node_id,
            form=values,
            expected_version=version_of(values.get("expected_version", ""), "node"),
            expected_labels=values.get("expected_labels", ""),
        )
    except NODE_ACTION_ERRORS as error:
        return _node_problem(
            request,
            swarm,
            actor,
            error,
            environment_id,
            node_id,
            swarm_path(request, "node_labels", environment_id=environment_id, node_id=node_id),
            "Edit node labels",
        )
    notice = "labels_unchanged" if changed.unchanged else "labels_changed"
    return redirect(request, _detail_href(request, environment_id, node_id), [notice_flash(notice)])


@router.get(
    "/nodes/{node_id}/remove",
    response_class=HTMLResponse,
    name="environment_swarm_node_remove",
)
async def remove_confirm(
    node_id: NodeId, request: Request, swarm: Swarm, actor: CurrentUser, environment_id: PathId
) -> Response:
    """Name what removing a node does, or why it cannot be removed; administrators only."""
    try:
        impact = await swarm.queries.remove_node_impact(actor, environment_id, node_id)
    except ACTION_ERRORS as error:
        return _node_problem(
            request, swarm, actor, error, environment_id, node_id, None, "Remove node"
        )
    return page_response(
        request,
        "swarm/nodes/remove_confirm.html",
        {
            "impact": impact,
            "detail_href": _detail_href(request, environment_id, node_id),
            "run_href": swarm_path(
                request, "node_remove_run", environment_id=environment_id, node_id=node_id
            ),
        },
    )


@router.post(
    "/nodes/{node_id}/remove",
    response_class=HTMLResponse,
    name="environment_swarm_node_remove_run",
)
async def run_remove(
    node_id: NodeId,
    request: Request,
    swarm: Swarm,
    actor: CurrentUser,
    environment_id: PathId,
    expected_version: Field = "",
    expected_hostname: Field = "",
) -> Response:
    """Remove the node that was reviewed from the swarm."""
    try:
        await swarm.nodes.remove(
            actor,
            environment_id,
            node_id,
            expected_version=version_of(expected_version, "node"),
            expected_hostname=expected_hostname,
        )
    except NODE_ACTION_ERRORS as error:
        return _node_problem(
            request,
            swarm,
            actor,
            error,
            environment_id,
            node_id,
            swarm_path(request, "node_remove", environment_id=environment_id, node_id=node_id),
            "Remove node",
        )
    return redirect(
        request,
        swarm_path(request, "node_list", environment_id=environment_id),
        [notice_flash("node_removed")],
    )
