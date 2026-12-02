"""The label rows an archived container form carries into the create form."""

import pytest

from app.services.container_import import form_without_reserved_labels

SERVICE_ID_LABEL = "com.docker.swarm.service.id"


@pytest.mark.parametrize("key", [SERVICE_ID_LABEL, f" {SERVICE_ID_LABEL.upper()} "])
def test_the_swarm_service_id_label_row_is_dropped_with_its_value(key: str) -> None:
    form = {
        "image": "nginx:1",
        "label-0-key": "tier",
        "label-0-value": "db",
        "label-1-key": key,
        "label-1-value": "x" * 25,
    }

    assert form_without_reserved_labels(form) == {
        "image": "nginx:1",
        "label-0-key": "tier",
        "label-0-value": "db",
    }


def test_a_form_without_reserved_labels_is_returned_unchanged() -> None:
    form = {"image": "nginx:1", "label-0-key": "tier", "label-0-value": "db"}

    assert form_without_reserved_labels(form) == form
