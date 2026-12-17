"""Who may see an automation rule, and who may write one that acts on its targets."""

from typing import Final

from app.auth.errors import PermissionDenied, ResourceNotFound, ValidationFailed
from app.auth.principal import Principal
from app.db.engine import Session
from app.db.repositories.automation_rule import AutomationRule, AutomationRuleRepository
from app.db.repositories.clocked import Clock
from app.db.repositories.pagination import MAX_ROW_ID
from app.db.repositories.stack import StackListRepository
from app.db.repositories.user import UserRepository
from app.scheduler.registry import HandlerRegistry
from app.services.access import ResourceKey
from app.services.activity import SUBSYSTEMS
from app.services.authorisation import Authoriser
from app.services.automation_quick_add import QuickAddObject
from app.services.automation_rule_parameters import syncs
from app.services.environment_pass import EnvironmentPass
from app.services.jobs import NOT_AVAILABLE
from app.subsystems.base import Subsystem
from app.subsystems.selectors import ALL_KINDS, COMPOSE_ONLY, StackTarget, parse_selector_text

ADMINISTRATOR_ONLY: Final = "administrator role required"
NO_WRITE_ACCESS: Final = "You do not have write access to everything this automation would act on."
NO_CREATE_ACCESS: Final = "You cannot create automations in this environment."


class AutomationRuleAccess:
    """Returns only rules the caller may see, and checks write access to what a rule acts on."""

    def __init__(
        self,
        *,
        db: Session,
        rules: AutomationRuleRepository,
        authoriser: Authoriser,
        subsystems: HandlerRegistry,
        clock: Clock,
    ) -> None:
        self._db = db
        self._rules = rules
        self._authoriser = authoriser
        self._subsystems = subsystems
        self._clock = clock

    async def get(self, actor: Principal, rule_id: int) -> AutomationRule:
        """Return a rule the caller owns, or any rule for an administrator."""
        rule = await self._rules.get(rule_id) if 1 <= rule_id <= MAX_ROW_ID else None
        if rule is None or not (actor.is_administrator or owns(actor, rule)):
            raise ResourceNotFound("not found")
        return rule

    def handler(self, subsystem: str) -> Subsystem:
        """Return the subsystem when rules can be made for it; ValidationFailed otherwise."""
        handler = self._subsystems.get(subsystem)
        if (
            not SUBSYSTEMS.get(subsystem, False)
            or not isinstance(handler, Subsystem)
            or handler.parameters_model is None
        ):
            raise ValidationFailed({"subsystem": NOT_AVAILABLE})
        return handler

    async def owner_is_administrator(self, rule: AutomationRule) -> bool:
        """Report whether the rule's owner is an administrator now."""
        if rule.created_by_user_id is None:
            return False
        owner = await UserRepository(self._db, self._clock).get(rule.created_by_user_id)
        return owner is not None and owner.role == "administrator"

    async def authorise_write(self, actor: Principal, rule: AutomationRule) -> None:
        """Raise unless the actor may write the rule: create access and access to its targets."""
        handler = self.handler(rule.subsystem)
        await self.authorise_target(
            actor, handler, rule.environment_id, rule.target_selector, rule.parameters
        )

    async def authorise_target(
        self,
        actor: Principal,
        handler: Subsystem,
        environment_id: int | None,
        selector: str,
        parameters: str,
    ) -> None:
        """Raise unless the actor may act on everything the selector names in the environment."""
        checked: EnvironmentPass | None = None
        if environment_id is None:
            if not actor.is_administrator:
                raise PermissionDenied(ADMINISTRATOR_ONLY)
        else:
            checked = await self._authoriser.require_create(actor, environment_id)
        await handler.authorise_target(actor, checked, selector, self._authoriser)
        await self._require_compose_stacks(actor, handler, environment_id, selector, parameters)

    async def authorise_added(
        self,
        actor: Principal,
        handler: Subsystem,
        obj: QuickAddObject,
        selector: str,
        parameters: str,
    ) -> None:
        """Raise unless the actor may act on the target as it stands with the object added."""
        try:
            environment_id = await self._authoriser.require_create(actor, obj.environment_id)
        except PermissionDenied:
            raise PermissionDenied(NO_CREATE_ACCESS) from None
        try:
            await handler.authorise_target(actor, environment_id, selector, self._authoriser)
            await self._require_compose_stacks(
                actor, handler, obj.environment_id, selector, parameters
            )
        except PermissionDenied:
            raise PermissionDenied(NO_WRITE_ACCESS) from None

    async def _require_compose_stacks(
        self,
        actor: Principal,
        handler: Subsystem,
        environment_id: int | None,
        selector: str,
        parameters: str,
    ) -> None:
        if environment_id is None or not syncs(handler.name, parameters):
            return
        parsed = parse_selector_text(selector, ALL_KINDS)
        if not isinstance(parsed, StackTarget):
            return
        found = await StackListRepository(self._db).kinds_folded(environment_id, parsed.names)
        for name, kind in found.values():
            try:
                await self._authoriser.require_access(
                    actor, ResourceKey(environment_id, "stack", name), "write"
                )
            except (PermissionDenied, ResourceNotFound):
                continue
            if kind != "compose":
                raise ValidationFailed({"target_selector": COMPOSE_ONLY})


def owns(actor: Principal, rule: AutomationRule) -> bool:
    """Report whether the rule is the actor's own to manage."""
    # A rule with no environment is an administrator's alone, whoever created it.
    return rule.environment_id is not None and rule.created_by_user_id == actor.user_id
