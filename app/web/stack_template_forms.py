"""What a stack create form takes from a custom template named by the request."""

from typing import Literal

from fastapi import Request

from app.services.template_prefill import custom_stack_prefill
from app.web.stack_pages import FormState, VariableRow, padded, padded_files
from app.web.template_forms import TemplatePanel, bound_custom, bound_custom_ref


def usable_ref(request: Request, kind: Literal["compose", "swarm"]) -> str | None:
    """Return `custom:<id>` when the request names a custom template of this kind."""
    custom = bound_custom(request)
    if custom is None or custom.kind != kind:
        return None
    return bound_custom_ref(request)


def custom_state(request: Request, kind: Literal["compose", "swarm"]) -> FormState | None:
    """Return the form filled from the custom template, or None when it cannot be used here."""
    custom = bound_custom(request)
    if custom is None or custom.kind != kind:
        return None
    prefill = custom_stack_prefill(
        title=custom.title, compose_file=custom.compose_file, variables=custom.variables
    )
    rows = [
        VariableRow(index, row.name, row.value, row.secret, False, False)
        for index, row in enumerate(prefill.variables)
    ]
    return FormState(
        name=prefill.name,
        compose_text=prefill.compose_text,
        rows=padded(rows),
        file_rows=padded_files([]),
    )


def custom_panel(request: Request, kind: Literal["compose", "swarm"]) -> TemplatePanel | None:
    """Describe the custom template on the form, or the lack of it on a page load."""
    custom = bound_custom(request)
    if custom is None or custom.kind != kind:
        return None
    href = str(request.app.url_path_for("custom_template_edit", template_id=custom.id))
    return TemplatePanel(custom.title, "", href, (), (), custom=True)
