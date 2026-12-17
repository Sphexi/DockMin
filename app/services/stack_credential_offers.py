"""The credential choices a stack's images need or can take."""

from collections.abc import Sequence

from app.auth.principal import Principal
from app.services.image_bindings import CredentialOffer, ImageBindingService


class StackCredentialOffers:
    """Describes the credentials the caller may pull each reference with."""

    def __init__(self, bindings: ImageBindingService | None) -> None:
        self._bindings = bindings

    async def credential_offers(
        self, actor: Principal, environment_id: int, references: Sequence[str]
    ) -> tuple[CredentialOffer, ...]:
        """Describe the credential choice each reference needs; nothing without registry support."""
        if self._bindings is None:
            return ()
        return tuple(
            [
                await self._bindings.offer(actor, environment_id, reference)
                for reference in dict.fromkeys(references)
            ]
        )

    async def credential_pickers(
        self, actor: Principal, environment_id: int, references: Sequence[str]
    ) -> tuple[CredentialOffer, ...]:
        """Describe the credential picker each reference shows; nothing without registry support."""
        if self._bindings is None:
            return ()
        return tuple(
            [
                await self._bindings.picker(actor, environment_id, reference)
                for reference in dict.fromkeys(references)
            ]
        )
