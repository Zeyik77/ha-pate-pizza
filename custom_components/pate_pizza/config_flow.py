"""Installation et options."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel

from .const import (
    CONF_DRY_DIVISOR, CONF_FRICTION, CONF_NOTIFY, CONF_ROOM_SENSOR, CONF_ROOM_TEMP, CONF_TARGET_TEMP, DEFAULTS, DOMAIN,
)


def _number(low: float, high: float, step: float, unit: str | None = None) -> sel.NumberSelector:
    config = sel.NumberSelectorConfig(min=low, max=high, step=step, mode=sel.NumberSelectorMode.BOX)
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(config)


def _schema(hass: HomeAssistant, current: dict[str, Any]) -> vol.Schema:
    hidden = {"notify", "send_message", "persistent_notification"}
    targets = sorted(f"notify.{s}" for s in hass.services.async_services_for_domain("notify") if s not in hidden)
    values = {**DEFAULTS, **current}
    return vol.Schema({
        vol.Optional(CONF_NOTIFY, default=values[CONF_NOTIFY]): sel.SelectSelector(
            sel.SelectSelectorConfig(options=targets, multiple=True, custom_value=True,
                                     mode=sel.SelectSelectorMode.DROPDOWN)
        ),
        vol.Optional(
            CONF_ROOM_SENSOR, description={"suggested_value": current.get(CONF_ROOM_SENSOR)}
        ): sel.EntitySelector(sel.EntitySelectorConfig(domain="sensor", device_class="temperature")),
        vol.Required(CONF_ROOM_TEMP, default=values[CONF_ROOM_TEMP]): _number(5, 40, 0.5, "°C"),
        vol.Required(CONF_TARGET_TEMP, default=values[CONF_TARGET_TEMP]): _number(18, 30, 0.5, "°C"),
        vol.Required(CONF_FRICTION, default=values[CONF_FRICTION]): _number(0, 20, 0.5, "°C"),
        vol.Required(CONF_DRY_DIVISOR, default=values[CONF_DRY_DIVISOR]): _number(1.5, 4, 0.1),
    })


class PizzaConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Pâte à pizza", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(self.hass, {}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PizzaOptionsFlow()


class PizzaOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_schema(self.hass, dict(self.config_entry.options)))
