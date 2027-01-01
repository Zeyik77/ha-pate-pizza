"""Capteurs : étape, horaires, quantités."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import MATCH_ALL, UnitOfMass, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PizzaConfigEntry, dough
from .const import CONF_TARGET_TEMP, DOMAIN
from .entity import PizzaEntity
from .manager import PizzaManager

STAGES = [
    "aucune", "preferment", "preferment_frigo", "petrissage", "frigo", "boulage", "patons_frigo", "sortie",
    "prechauffage", "cuisson", "a_noter",
]


@dataclass(frozen=True, kw_only=True)
class PizzaSensorDescription(SensorEntityDescription):
    value: Callable[[PizzaManager], str | float | datetime | None]


def _mass(key: str, digits: int = 0) -> PizzaSensorDescription:
    return PizzaSensorDescription(
        key=key, device_class=SensorDeviceClass.WEIGHT, native_unit_of_measurement=UnitOfMass.GRAMS,
        suggested_display_precision=digits, value=lambda m: m.quantities[key],
    )


def _water_temp(manager: PizzaManager) -> float | None:
    """Celle de la prochaine étape où l'on verse de l'eau."""
    temps = manager.water_temps
    if temps["pref"] is not None and manager.stage in ("aucune", "preferment"):
        return temps["pref"]
    return temps["knead"]


SENSORS = [
    PizzaSensorDescription(
        key="next_time", device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda m: step["at"] if (step := m.next_step) else None,
    ),
    PizzaSensorDescription(
        key="water_temp", device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS, value=_water_temp,
    ),
    _mass("flour"), _mass("water"), _mass("salt", 1), _mass("yeast", 2),
]


async def async_setup_entry(
    hass: HomeAssistant, entry: PizzaConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    manager = entry.runtime_data
    async_add_entities([StageSensor(manager), *(PizzaSensor(manager, d) for d in SENSORS)])


class PizzaSensor(PizzaEntity, SensorEntity):
    entity_description: PizzaSensorDescription

    def __init__(self, manager: PizzaManager, description: PizzaSensorDescription) -> None:
        super().__init__(manager, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | float | datetime | None:
        return self.entity_description.value(self.manager)


class StageSensor(PizzaEntity, SensorEntity):
    """Prochaine étape à faire ; porte aussi toutes les données lues par la carte."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STAGES
    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, manager: PizzaManager) -> None:
        super().__init__(manager, "stage")

    @property
    def native_value(self) -> str:
        return self.manager.stage

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        m = self.manager
        # Copie : Home Assistant compare à l'état précédent et n'envoie que les différences à la carte.
        # Un objet partagé, modifié sur place, lui paraîtrait inchangé.
        return deepcopy({
            "integration": DOMAIN,
            "recipe": m.active_recipe,
            "quantities": m.quantities,
            "water_temps": m.water_temps,
            "room_temp": m.room_temp,
            "bake_at": m.bake_at.isoformat(),
            "started_at": m.batch["started_at"] if m.batch else None,
            "plan": [{**s, "at": s["at"].isoformat()} for s in m.plan],
            "presets": [
                {"key": k, "name": r["name"], "custom": k in m.saved} for k, r in {**dough.PRESETS, **m.saved}.items()
            ],
            "limits": dough.LIMITS,
            "journal": m.journal,
            "target_temp": m.option(CONF_TARGET_TEMP),
            "friction": {
                "value": m.friction, "measured": m.friction_measured,
                "count": m.learned["count"] if m.friction_measured else 0,
            },
            "knead": m.batch.get("knead") if m.batch else None,
            "delay": m.delay,
            "timers": m.timers,
            "countdown": m.countdown,
            "photos": "image_upload" in m.hass.data,
        })
