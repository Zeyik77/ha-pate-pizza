"""Agenda des étapes de la fournée en cours."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PizzaConfigEntry
from .entity import PizzaEntity

DURATION = timedelta(minutes=30)


async def async_setup_entry(
    hass: HomeAssistant, entry: PizzaConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([PizzaCalendar(entry.runtime_data, "steps")])


class PizzaCalendar(PizzaEntity, CalendarEntity):
    def _events(self) -> list[CalendarEvent]:
        if not self.manager.batch:
            return []
        return [
            CalendarEvent(
                start=dt_util.as_local(s["at"]), end=dt_util.as_local(s["at"]) + DURATION, summary=f"🍕 {s['name']}",
                description="\n".join([*(f"{i['name']} : {i['qty']}" for i in s["items"]), s["text"]]),
            )
            for s in self.manager.plan
        ]

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        return next((e for e in self._events() if e.end > now), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [e for e in self._events() if e.start < end_date and e.end > start_date]
