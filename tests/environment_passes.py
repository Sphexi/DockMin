"""Builds the pass a test hands to code that a service would reach after its own check."""

from app.services.environment_pass import EnvironmentPass, checked_pass


def passed(environment_id: int) -> EnvironmentPass:
    """Return a pass for the environment, as a successful check would."""
    return checked_pass(environment_id)
