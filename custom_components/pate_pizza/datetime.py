"""Heure de cuisson, point de départ du planning à rebours."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PizzaConfigEntry
from .entity import PizzaEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: PizzaConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([BakeTime(entry.runtime_data, "bake_at")])


class BakeTime(PizzaEntity, DateTimeEntity):
    @property
    def native_value(self) -> datetime:
        return self.manager.bake_at

    async def async_set_value(self, value: datetime) -> None:
        self.manager.set_bake_time(value)
