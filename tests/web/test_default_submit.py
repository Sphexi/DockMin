"""Enter in a field presses a form's first submit button, which must be the form's main action."""

import re
from collections.abc import Iterator

import pytest

from tests.web.helpers import relative_name, strip_jinja_comments, template_files
from tests.web.html_tree import Node, Page
from tests.web.page_world import Key, world_pages  # noqa: F401

pytestmark = pytest.mark.xdist_group("page-world")

MAIN = frozenset({"btn--primary", "btn--danger"})
SUBMITTED = ("name", "value", "formaction", "disabled")
MIN_FORMS_WITH_A_DEFAULT = 10
FORM = re.compile(r"<form\b.*?</form>", re.DOTALL)
SUBMIT = re.compile(r"<button\b[^>]*?type=\"submit\"[^>]*>", re.DOTALL)
MACRO = re.compile(r"{%-? macro (\w+)\(.*?{%-? endmacro", re.DOTALL)
CALL = re.compile(r"{{-? *(\w+)\(|{%-? call (\w+)\(")
DEFAULT_SUBMIT = "default_submit"


def _is_submit(node: Node) -> bool:
    if node.tag == "button":
        return node.attrs.get("type", "submit") == "submit"
    return node.tag == "input" and node.attrs.get("type") in ("submit", "image")


def _submits(page: Page, form: Node) -> list[Node]:
    return [
        node
        for node in page.nodes
        if _is_submit(node)
        and (
            node.attrs["form"] == form.attrs.get("id")
            if "form" in node.attrs
            else form in node.ancestors()
        )
    ]


def _is_unseen(button: Node) -> bool:
    return (
        "visually-hidden" in button.classes()
        and button.attrs.get("tabindex") == "-1"
        and button.attrs.get("aria-hidden") == "true"
    )


def _action(button: Node) -> tuple[str, ...]:
    values = tuple(button.attrs.get(name, "-") for name in SUBMITTED)
    return (*values, button.text(skip_hidden=False))


def _first_is_main(buttons: list[Node]) -> bool:
    """Report whether the first button is the main one, or an unseen copy of it."""
    if len(buttons) == 1:
        return True
    first, *rest = buttons
    if not _is_unseen(first):
        return bool(MAIN & first.classes())
    main = next((button for button in rest if MAIN & button.classes()), None)
    return main is not None and _action(first) == _action(main)


def _forms(pages: dict[Key, Page]) -> Iterator[tuple[str, list[Node]]]:
    for (role, label), page in pages.items():
        for form in page.tags("form"):
            buttons = _submits(page, form)
            if buttons:
                yield f"{role}/{label}: {form.attrs.get('action')}", buttons


def test_the_first_submit_button_of_every_rendered_form_is_its_main_action(
    pages: dict[Key, Page],
) -> None:
    forms = list(_forms(pages))

    assert [name for name, buttons in forms if not _first_is_main(buttons)] == []
    defaulted = [name for name, buttons in forms if _is_unseen(buttons[0])]
    assert len(defaulted) >= MIN_FORMS_WITH_A_DEFAULT


def _button(text: str, attributes: str) -> str:
    return f'<button type="submit" {attributes}>{text}</button>'


UNSEEN = 'class="visually-hidden" tabindex="-1" aria-hidden="true"'
ROWS = _button("Add rows", 'class="btn" name="rows" value="label"')
SAVE = _button("Save", 'class="btn btn--primary" name="next" value="save"')


@pytest.mark.parametrize(
    ("markup", "accepted"),
    [
        pytest.param(ROWS + SAVE, False, id="another button first"),
        pytest.param(SAVE + ROWS, True, id="main button first"),
        pytest.param(
            _button("Save", f'{UNSEEN} name="next" value="save"') + ROWS + SAVE,
            True,
            id="unseen copy first",
        ),
        pytest.param(_button("Save", UNSEEN) + ROWS + SAVE, False, id="copy without the value"),
        pytest.param(
            _button("Save", 'class="visually-hidden" name="next" value="save"') + ROWS + SAVE,
            False,
            id="copy reached by Tab",
        ),
    ],
)
def test_the_check_tells_a_main_action_from_another_button(markup: str, accepted: bool) -> None:
    page = Page(200, f'<form action="/a">{markup}</form>')

    [(_, buttons)] = list(_forms({("admin", "sample"): page}))

    assert _first_is_main(buttons) is accepted


def _called(source: str) -> list[str]:
    return [first or second for first, second in CALL.findall(source)]


def _macros_that_submit(sources: dict[str, str]) -> frozenset[str]:
    """Name every macro that renders a submit button, itself or through another macro."""
    bodies = [(m[1], m[0]) for source in sources.values() for m in MACRO.finditer(source)]
    found = {name for name, body in bodies if SUBMIT.search(FORM.sub("", body))}
    while True:
        more = {name for name, body in bodies if found & set(_called(FORM.sub("", body)))}
        if more <= found:
            return frozenset(found)
        found |= more


def _leads_with_a_row_button(form: str, submitting: frozenset[str]) -> bool:
    """Report whether a macro's submit button comes before the form's own first one."""
    own = SUBMIT.search(form)
    before = form[: own.start()] if own else form
    calls = [name for name in _called(before) if name in submitting]
    return bool(calls) and calls[0] != DEFAULT_SUBMIT


def test_no_template_puts_a_row_button_before_the_main_action_of_its_form() -> None:
    sources = {
        relative_name(path): strip_jinja_comments(path.read_text(encoding="utf-8"))
        for path in template_files()
    }
    submitting = _macros_that_submit(sources)

    offenders = [
        name
        for name, source in sources.items()
        for form in FORM.findall(source)
        if _leads_with_a_row_button(form, submitting)
    ]

    assert {DEFAULT_SUBMIT, "key_value_rows", "variables_block", "target_rows"} <= submitting
    assert offenders == []
