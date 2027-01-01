"""Constantes de l'intégration Pâte à pizza."""

from homeassistant.const import Platform

DOMAIN = "pate_pizza"
VERSION = "1.0.3"
PLATFORMS = [Platform.BUTTON, Platform.CALENDAR, Platform.DATETIME, Platform.SENSOR]

CARD_FILE = "pate-pizza-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"

CONF_NOTIFY = "notify"
CONF_ROOM_SENSOR = "room_sensor"
CONF_ROOM_TEMP = "room_temp"
CONF_TARGET_TEMP = "target_temp"
CONF_FRICTION = "friction"
CONF_DRY_DIVISOR = "dry_divisor"

DEFAULTS = {
    CONF_NOTIFY: [],
    CONF_ROOM_TEMP: 20.0,
    CONF_TARGET_TEMP: 24.0,
    CONF_FRICTION: 5.0,
    CONF_DRY_DIVISOR: 2.0,
}

EVENT_STEP = f"{DOMAIN}_step"
ACTION_DONE = "PATE_PIZZA_FAIT"
ACTION_SNOOZE = "PATE_PIZZA_RAPPEL"
EVENT_TIMER = f"{DOMAIN}_timer"
SNOOZE_MINUTES = 10
ROOM_RANGE = (19, 24)  # levée à température ambiante
ROOM_ALERT_MINUTES = 10
TIMERS = {"petrissage": 600, "cuisson": 90}  # secondes proposées au départ
MAX_JOURNAL = 40
