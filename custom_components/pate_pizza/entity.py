"""Base commune des entités."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, VERSION
from .manager import PizzaManager


class PizzaEntity(Entity):
    """Entité mise à jour par le gestionnaire."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: PizzaManager, key: str) -> None:
        self.manager = manager
        self._attr_translation_key = key
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)}, name="Pâte à pizza",
            entry_type=DeviceEntryType.SERVICE, sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.manager.async_listen(self.async_write_ha_state))
