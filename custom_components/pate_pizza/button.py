"""Boutons : lancer la fournée, valider l'étape."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PizzaConfigEntry
from .entity import PizzaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: PizzaConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PizzaButton(entry.runtime_data, key) for key in ("start", "step_done")])


class PizzaButton(PizzaEntity, ButtonEntity):
    @property
    def available(self) -> bool:
        if self.translation_key == "start":
            return self.manager.batch is None
        return self.manager.next_step is not None

    async def async_press(self) -> None:
        getattr(self.manager, self.translation_key)()
