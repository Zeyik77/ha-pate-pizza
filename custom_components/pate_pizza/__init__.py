"""Pâte à pizza : calcul de recette, planning à rebours, rappels et journal."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import dough
from .const import DOMAIN, PLATFORMS, TIMERS
from .frontend import async_remove_card, async_setup_card
from .manager import PizzaManager

type PizzaConfigEntry = ConfigEntry[PizzaManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_NAME = vol.All(cv.string, vol.Strip, vol.Length(min=1, max=60))
_STARS = vol.All(vol.Coerce(int), vol.Range(min=1, max=5))
_INTEGERS = {"balls"}
_RECIPE_SCHEMA = vol.Schema({
    vol.Optional("preset"): cv.string,
    vol.Optional("name"): _NAME,
    vol.Optional("method"): vol.In(dough.METHODS),
    vol.Optional("yeast"): vol.In(dough.YEASTS),
    **{
        vol.Optional(key): vol.All(vol.Coerce(int if key in _INTEGERS else float), vol.Range(min=low, max=high))
        for key, (low, high) in dough.LIMITS.items()
    },
})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Déclare les actions."""

    def manager() -> PizzaManager:
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries:
            raise ServiceValidationError("L'intégration Pâte à pizza n'est pas chargée")
        return entries[0].runtime_data

    def register(name: str, schema: dict[Any, Any] | vol.Schema, run: Any) -> None:
        async def handler(call: ServiceCall) -> None:
            run(manager(), dict(call.data))

        hass.services.async_register(DOMAIN, name, handler, schema if isinstance(schema, vol.Schema) else vol.Schema(schema))

    register("set_recipe", _RECIPE_SCHEMA, lambda m, d: m.set_recipe(d))
    register("save_recipe", {vol.Required("name"): _NAME}, lambda m, d: m.save_recipe(d["name"]))
    register("delete_recipe", {vol.Required("key"): cv.string}, lambda m, d: m.delete_recipe(d["key"]))
    register("set_bake_time", {vol.Optional("when"): cv.datetime}, lambda m, d: m.set_bake_time(d.get("when")))
    register("start", {}, lambda m, d: m.start())
    register("step_done", {vol.Optional("step"): cv.string}, lambda m, d: m.step_done(d.get("step")))
    register("step_undo", {}, lambda m, d: m.step_undo())
    register("cancel", {}, lambda m, d: m.cancel())
    register("finish", {
        vol.Required("rating"): _STARS,
        vol.Optional("notes", default=""): vol.All(cv.string, vol.Length(max=500)),
        vol.Optional("crumb"): _STARS,
        vol.Optional("handling"): _STARS,
        vol.Optional("taste"): _STARS,
        vol.Optional("flour"): vol.All(cv.string, vol.Strip, vol.Length(max=60)),
        vol.Optional("bake_seconds"): vol.All(vol.Coerce(int), vol.Range(min=20, max=3600)),
        vol.Optional("photo"): cv.string,
    }, lambda m, d: m.finish(d.pop("rating"), d.pop("notes"), d))
    register("set_dough_temp", {
        vol.Required("temperature"): vol.All(vol.Coerce(float), vol.Range(min=10, max=40)),
    }, lambda m, d: m.set_dough_temp(d["temperature"]))
    register("reset_friction", {}, lambda m, d: m.reset_friction())
    register("adjust", {vol.Required("mode"): vol.In(["repas", "frigo", "garder"])}, lambda m, d: m.adjust(d["mode"]))
    register("timer_start", {
        vol.Required("timer"): vol.In(list(TIMERS)),
        vol.Optional("seconds"): vol.All(vol.Coerce(int), vol.Range(min=10, max=3600)),
    }, lambda m, d: m.timer_start(d["timer"], d.get("seconds")))
    register("timer_stop", {}, lambda m, d: m.timer_stop())
    register("reuse", {vol.Required("id"): cv.string}, lambda m, d: m.reuse(d["id"]))
    register("delete_journal", {vol.Required("id"): cv.string}, lambda m, d: m.delete_journal(d["id"]))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PizzaConfigEntry) -> bool:
    manager = PizzaManager(hass, entry)
    await manager.async_load()
    entry.runtime_data = manager
    await async_setup_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.async_start()
    entry.async_on_unload(manager.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: PizzaConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PizzaConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.store.async_save(entry.runtime_data._data())  # noqa: SLF001
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: PizzaConfigEntry) -> None:
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
    await async_remove_card(hass)
