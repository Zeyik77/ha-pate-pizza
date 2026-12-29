"""État de la recette, de la fournée en cours et du journal."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_track_point_in_time, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from . import dough
from .const import (
    ACTION_DONE, ACTION_SNOOZE, CONF_DRY_DIVISOR, CONF_FRICTION, CONF_NOTIFY, CONF_ROOM_SENSOR, CONF_ROOM_TEMP,
    CONF_TARGET_TEMP, DEFAULTS, DOMAIN, EVENT_STEP, EVENT_TIMER, MAX_JOURNAL, ROOM_ALERT_MINUTES, ROOM_RANGE,
    SNOOZE_MINUTES, TIMERS,
)

_LOGGER = logging.getLogger(__name__)

PORTIONS = {"balls", "ball_weight", "yeast"}  # les changer ne fait pas une autre recette
MODIFIED = " (modifiée)"
PRESETS_VERSION = 2
# Recettes fournies par la 1.0, remplacées par celles de l'e-book.
RETIRED = {
    "Napolitaine contemporaine 75 % biga", "Biga 50 %, nuit au frigo", "Poolish de la veille", "Directe 24 h au froid",
}


# Noms des versions précédentes.
RENAMED = {
    "Directe 24 h au froid": "Direct 24h à TC",
    "Directe 6 à 8 h, température ambiante": "Direct 6 à 8h à TA",
    "Mode pizzaiolo activé (biga)": "Biga 35% 48h",
}


def _filled(recipe: dict[str, Any]) -> dict[str, Any]:
    return {**dough.NEUTRAL, **recipe}


def _upgraded(recipe: dict[str, Any]) -> dict[str, Any]:
    recipe = _filled(recipe)
    base = recipe["name"].removesuffix(MODIFIED)
    if base in RENAMED and recipe["point_h"] > 0:  # la 1.0 avait une autre recette du même nom, sans pointage
        recipe["name"] = RENAMED[base] + recipe["name"][len(base):]
    return recipe


class PizzaManager:
    """Source unique de vérité, partagée par les entités, les actions et la carte."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.recipe: dict[str, Any] = dict(dough.PRESETS[dough.DEFAULT_PRESET])
        self.saved: dict[str, dict[str, Any]] = {}
        self.journal: list[dict[str, Any]] = []
        self.batch: dict[str, Any] | None = None
        self.bake_at: datetime = self.earliest_dinner()
        self.learned: dict[str, Any] | None = None  # échauffement du pétrin déduit des mesures
        self.timers: dict[str, int] = dict(TIMERS)  # dernières durées utilisées
        self.countdown: dict[str, Any] | None = None
        self._countdown: CALLBACK_TYPE | None = None
        self._room_alert: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        self._timer: CALLBACK_TYPE | None = None
        self._snooze: CALLBACK_TYPE | None = None
        self._unsubs: list[CALLBACK_TYPE] = []

    # --- cycle de vie -------------------------------------------------------------------------------------------

    async def async_load(self) -> None:
        if data := await self.store.async_load():
            stored = _upgraded(data["recipe"])
            self.saved = {key: _filled(recipe) for key, recipe in data["saved"].items()}
            self.journal = [{**item, "recipe": _upgraded(item["recipe"])} for item in data["journal"]]
            if batch := data["batch"]:
                self.batch = {**batch, "recipe": _upgraded(batch["recipe"])}
            self.learned = data.get("learned")
            self.timers.update(data.get("timers", {}))
            if data.get("presets", 1) < PRESETS_VERSION and stored["name"].removesuffix(MODIFIED) in RETIRED:
                self.recipe.update({key: stored[key] for key in PORTIONS})
                if self.batch:
                    self.bake_at = dt_util.parse_datetime(data["bake_at"]) or self.bake_at
                self.store.async_delay_save(self._data, 1)
            else:
                self.recipe = stored
                self.bake_at = dt_util.parse_datetime(data["bake_at"]) or self.bake_at

    @callback
    def async_start(self) -> None:
        if sensor := self.entry.options.get(CONF_ROOM_SENSOR):
            self._unsubs.append(async_track_state_change_event(self.hass, sensor, self._room_changed))
        self._unsubs.append(self.hass.bus.async_listen("mobile_app_notification_action", self._on_action))
        self._schedule()
        self._check_room()

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_timers()
        self._stop_countdown()

    def _cancel_timers(self) -> None:
        for name in ("_timer", "_snooze", "_room_alert"):
            if unsub := getattr(self, name):
                unsub()
                setattr(self, name, None)

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def _refresh(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _changed(self) -> None:
        self.store.async_delay_save(self._data, 1)
        self._schedule()
        self._check_room()
        self._refresh()

    def _data(self) -> dict[str, Any]:
        return {
            "recipe": self.recipe, "saved": self.saved, "journal": self.journal, "batch": self.batch,
            "bake_at": self.bake_at.isoformat(), "presets": PRESETS_VERSION, "learned": self.learned,
            "timers": self.timers,
        }

    # --- lecture ------------------------------------------------------------------------------------------------

    def option(self, key: str) -> Any:
        return self.entry.options.get(key, DEFAULTS.get(key))

    @property
    def room_temp(self) -> float:
        if (entity_id := self.option(CONF_ROOM_SENSOR)) and (state := self.hass.states.get(entity_id)):
            try:
                value = float(state.state)
                unit = state.attributes.get("unit_of_measurement", UnitOfTemperature.CELSIUS)
                value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
                if 0 <= value <= 45:
                    return round(value, 1)
            except Exception:  # noqa: BLE001 - capteur indisponible ou unité inattendue : valeur fixe
                _LOGGER.debug("Température illisible sur %s", entity_id)
        return float(self.option(CONF_ROOM_TEMP))

    @property
    def active_recipe(self) -> dict[str, Any]:
        """Celle de la fournée en cours, figée ; sinon l'affichée, levure ajustée à la cuisine si besoin."""
        if self.batch:
            return self.batch["recipe"]
        if self.recipe["yeast_auto"]:
            return {**self.recipe, "yeast_pct": dough.auto_yeast(self.room_temp)}
        return self.recipe

    @property
    def quantities(self) -> dict[str, float]:
        return dough.quantities(self.active_recipe, self.option(CONF_DRY_DIVISOR))

    @property
    def water_temps(self) -> dict[str, Any]:
        temps = dough.water_temps(
            self.active_recipe, self.quantities, self.room_temp, self.option(CONF_TARGET_TEMP), self.friction,
            measured=self.friction_measured,
        )
        if self.batch and (knead := self.batch.get("knead")):  # pâte déjà pétrie : valeur figée
            temps = {**temps, "knead": knead["water"], "too_warm": False}
        return temps

    @property
    def friction_measured(self) -> bool:
        """Changer le réglage à la main annule les mesures."""
        return bool(self.learned) and self.learned["option"] == self.option(CONF_FRICTION)

    @property
    def friction(self) -> float:
        return self.learned["value"] if self.friction_measured else self.option(CONF_FRICTION)

    @property
    def plan(self) -> list[dict[str, Any]]:
        """Étapes, avec leur état quand une fournée est en cours."""
        steps = dough.build_plan(
            self.active_recipe, self.quantities, self.water_temps, self.bake_at, self.option(CONF_TARGET_TEMP)
        )
        done = self.batch["done"] if self.batch else {}
        return [{**step, "done_at": done.get(step["key"])} for step in steps]

    @property
    def next_step(self) -> dict[str, Any] | None:
        return next((s for s in self.plan if not s["done_at"]), None) if self.batch else None

    @property
    def last_done(self) -> dict[str, Any] | None:
        return next((s for s in reversed(self.plan) if s["done_at"]), None) if self.batch else None

    @property
    def delay(self) -> dict[str, Any] | None:
        """Retard pris sur la dernière étape faite, et ce qui peut l'absorber."""
        if not self.batch or not self.next_step or not (last := self.last_done):
            return None
        if self.batch.get("kept") == last["key"]:
            return None
        if not dough.ambient_after(self.active_recipe, last["key"]) and last["key"] != "prechauffage":
            return None  # au frigo : la durée raccourcit d'elle-même, sans risque
        late = dt_util.parse_datetime(last["done_at"]) - last["at"]
        minutes = round(late.total_seconds() / 60) - dough.WORK_MINUTES.get(last["key"], 5)
        if minutes < 10:
            return None
        field = dough.cold_to_shorten(self.active_recipe, last["key"], minutes / 60)
        return {"minutes": minutes, "cold": field, "cold_h": self.active_recipe[field] if field else None}

    @property
    def stage(self) -> str:
        if not self.batch:
            return "aucune"
        return step["key"] if (step := self.next_step) else "a_noter"

    def earliest_dinner(self) -> datetime:
        """Le premier 19 h 30 qui laisse le temps de tout faire."""
        ready = dt_util.now() + timedelta(hours=dough.total_hours(self.recipe))
        dinner = ready.replace(hour=19, minute=30, second=0, microsecond=0)
        return dinner if dinner >= ready else dinner + timedelta(days=1)

    # --- recette ------------------------------------------------------------------------------------------------

    @callback
    def set_recipe(self, changes: dict[str, Any]) -> None:
        recipe = dict(self.recipe)
        if preset := changes.pop("preset", None):
            source = dough.PRESETS.get(preset) or self.saved.get(preset)
            if source is None:
                raise ServiceValidationError(f"Recette inconnue : {preset}")
            recipe = dict(source)
            if preset in dough.PRESETS:
                recipe.update({key: self.recipe[key] for key in PORTIONS})
        method = changes.get("method", recipe["method"])
        if method != recipe["method"]:
            recipe.update(dough.METHOD_DEFAULTS[method], method=method, name=dough.CUSTOM_NAMES[method])
        renamed = "name" in changes or recipe["name"] in dough.CUSTOM_NAMES.values()
        renamed = renamed or all(recipe[k] == v or k in PORTIONS for k, v in changes.items())
        recipe.update(changes)
        if "yeast_pct" in changes:
            recipe["yeast_auto"] = False
        if not renamed and not recipe["name"].endswith(MODIFIED):
            recipe["name"] += MODIFIED
        try:
            dough.check(recipe)
        except dough.DoughError as err:
            raise ServiceValidationError(str(err)) from err
        self.recipe = recipe
        self._changed()

    @callback
    def save_recipe(self, name: str) -> None:
        self.recipe = {**self.recipe, "name": name}
        key = next((k for k, r in self.saved.items() if r["name"] == name), f"perso_{uuid4().hex[:8]}")
        self.saved[key] = dict(self.recipe)
        self._changed()

    @callback
    def delete_recipe(self, key: str) -> None:
        if self.saved.pop(key, None) is None:
            raise ServiceValidationError("Seules les recettes enregistrées peuvent être supprimées")
        self._changed()

    # --- fournée ------------------------------------------------------------------------------------------------

    @callback
    def set_bake_time(self, when: datetime | None) -> None:
        """Change l'heure de cuisson ; les étapes restantes suivent. None = premier dîner possible."""
        if when is None:
            if self.batch:
                raise ServiceValidationError("Indique une heure : une fournée est en cours")
            when = self.earliest_dinner()
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt_util.get_default_time_zone())
        self.bake_at = when
        self._replan()
        self._changed()

    @callback
    def _replan(self) -> None:
        if self.batch:
            now = dt_util.utcnow()
            self.batch["notified"] = [s["key"] for s in self.plan if s["done_at"] or s["at"] <= now]
            self._cancel_timers()

    @callback
    def adjust(self, mode: str) -> None:
        """Absorbe le retard : décaler le repas, raccourcir le frigo ou garder l'horaire."""
        batch = self._need_batch()
        if (delay := self.delay) is None:
            raise ServiceValidationError("Aucun retard à rattraper")
        if mode == "repas":
            self.bake_at += timedelta(minutes=delay["minutes"])
        elif mode == "frigo":
            if not (field := delay["cold"]):
                raise ServiceValidationError("Pas assez de temps au frigo pour absorber ce retard")
            batch["recipe"][field] = round(batch["recipe"][field] - delay["minutes"] / 60, 6)
        else:
            batch["kept"] = self.last_done["key"]
        self._replan()
        self._changed()

    @callback
    def set_dough_temp(self, temp: float) -> None:
        """Enregistre la température de pâte et en déduit l'échauffement du pétrin."""
        knead = self._need_batch().get("knead")
        if not knead or knead["water"] is None:
            raise ServiceValidationError("Valide d'abord le pétrissage")
        value = dough.friction_from(self.active_recipe, self.quantities, knead["room"], knead["water"], temp)
        if not -5 <= value <= 25:
            raise ServiceValidationError(f"{temp:g} °C semble impossible avec cette eau : vérifie la mesure")
        # Ressaisir une valeur remplace la précédente au lieu de s'y ajouter.
        previous = knead["before"]
        option = self.option(CONF_FRICTION)
        if previous and previous["option"] == option:
            count = previous["count"] + 1
            value = round((previous["value"] + value) / 2, 1)
        else:
            count = 1
        self.learned = {"value": value, "option": option, "count": count}
        knead["dough_temp"] = temp
        self._changed()

    @callback
    def reset_friction(self) -> None:
        self.learned = None
        if self.batch and (knead := self.batch.get("knead")):
            knead["before"] = None
        self._changed()

    @callback
    def start(self) -> None:
        if self.batch:
            raise ServiceValidationError("Une fournée est déjà en cours")
        if self.bake_at <= dt_util.utcnow():
            raise ServiceValidationError("L'heure de cuisson est déjà passée : choisis-en une nouvelle")
        self.batch = {
            "id": uuid4().hex[:8], "started_at": dt_util.utcnow().isoformat(),
            "recipe": dict(self.active_recipe), "done": {}, "notified": [],
        }
        self._changed()

    def _need_batch(self) -> dict[str, Any]:
        if not self.batch:
            raise ServiceValidationError("Aucune fournée en cours")
        return self.batch

    @callback
    def step_done(self, key: str | None = None) -> None:
        """Valide l'étape demandée (et celles d'avant), ou la prochaine."""
        batch = self._need_batch()
        plan = self.plan
        if key is None:
            if (step := self.next_step) is None:
                raise ServiceValidationError("Toutes les étapes sont faites")
            key = step["key"]
        keys = [s["key"] for s in plan]
        if key not in keys:
            raise ServiceValidationError(f"Étape absente de cette recette : {key}")
        now = dt_util.utcnow().isoformat()
        for done in keys[: keys.index(key) + 1]:
            batch["done"].setdefault(done, now)
            if done not in batch["notified"]:
                batch["notified"].append(done)
        if self._snooze:
            self._snooze()
            self._snooze = None
        if "petrissage" in batch["done"] and "knead" not in batch:
            batch["knead"] = {
                "room": self.room_temp, "water": self.water_temps["knead"], "before": self.learned, "dough_temp": None,
            }
        self._changed()

    @callback
    def step_undo(self) -> None:
        batch = self._need_batch()
        done = [s["key"] for s in self.plan if s["done_at"]]
        if not done:
            raise ServiceValidationError("Aucune étape à annuler")
        del batch["done"][done[-1]]
        batch.pop("kept", None)
        if done[-1] == "petrissage" and (knead := batch.pop("knead", None)) and knead["dough_temp"] is not None:
            self.learned = knead["before"]
        self._changed()

    @callback
    def cancel(self) -> None:
        self._need_batch()
        self.batch = None
        self._cancel_timers()
        self._changed()

    @callback
    def finish(self, rating: int, notes: str, extra: dict[str, Any] | None = None) -> None:
        batch = self._need_batch()
        extra = {k: v for k, v in (extra or {}).items() if v not in (None, "")}
        if "photo" in extra and not re.fullmatch(r"[0-9a-f]{32}", extra["photo"]):
            raise ServiceValidationError("Photo inconnue")
        if (temp := batch.get("knead", {}).get("dough_temp")) is not None:
            extra["dough_temp"] = temp
        self.journal.insert(0, {
            "id": batch["id"], "date": self.bake_at.isoformat(), "recipe": batch["recipe"],
            "rating": rating, "notes": notes.strip(), "room": self.room_temp, **extra,
        })
        for old in self.journal[MAX_JOURNAL:]:
            self._drop_photo(old)
        del self.journal[MAX_JOURNAL:]
        self.batch = None
        self._cancel_timers()
        self._changed()

    def _journal_entry(self, entry_id: str) -> dict[str, Any]:
        for item in self.journal:
            if item["id"] == entry_id:
                return item
        raise ServiceValidationError("Fournée introuvable dans le journal")

    @callback
    def reuse(self, entry_id: str) -> None:
        self.recipe = dict(self._journal_entry(entry_id)["recipe"])
        self._changed()

    @callback
    def delete_journal(self, entry_id: str) -> None:
        item = self._journal_entry(entry_id)
        self.journal.remove(item)
        self._drop_photo(item)
        self._changed()

    @callback
    def _drop_photo(self, item: dict[str, Any]) -> None:
        images = self.hass.data.get("image_upload")
        if images is None or not (photo := item.get("photo")):
            return

        async def _delete() -> None:
            try:
                await images.async_delete_item(photo)
            except Exception:  # noqa: BLE001 - photo déjà supprimée ailleurs
                _LOGGER.debug("Photo %s non supprimée", photo)

        self.hass.async_create_task(_delete())

    # --- minuteur -----------------------------------------------------------------------------------------------

    @callback
    def timer_start(self, kind: str, seconds: int | None) -> None:
        self._stop_countdown()
        seconds = seconds or self.timers[kind]
        self.timers[kind] = seconds
        end = dt_util.utcnow() + timedelta(seconds=seconds)
        self.countdown = {"kind": kind, "seconds": seconds, "end": end.isoformat()}
        self._countdown = async_track_point_in_time(self.hass, self._on_countdown, end)
        self._changed()

    @callback
    def timer_stop(self) -> None:
        self._stop_countdown()
        self._refresh()

    @callback
    def _stop_countdown(self) -> None:
        if self._countdown:
            self._countdown()
        self._countdown = self.countdown = None

    @callback
    def _on_countdown(self, _: datetime) -> None:
        kind = self.countdown["kind"]
        self._countdown = self.countdown = None
        self.hass.bus.async_fire(EVENT_TIMER, {"timer": kind})
        if kind == "petrissage":
            self._notify("⏱️ Pétrissage terminé", f"Mesure la pâte à cœur : {self.option(CONF_TARGET_TEMP):g} °C visés.",
                         f"{DOMAIN}_timer")
        else:
            self._notify("⏱️ Pizza cuite ?", "Jette un œil au four.", f"{DOMAIN}_timer")
        self._refresh()

    # --- température de la pièce --------------------------------------------------------------------------------

    def _room_problem(self) -> str | None:
        """Étape en levée ambiante alors que la pièce est hors plage."""
        if not self.option(CONF_ROOM_SENSOR) or not self.next_step or not (last := self.last_done):
            return None
        if not dough.ambient_after(self.active_recipe, last["key"]) or self.batch.get("room_alert") == last["key"]:
            return None
        return last["key"] if not ROOM_RANGE[0] <= self.room_temp <= ROOM_RANGE[1] else None

    @callback
    def _check_room(self) -> None:
        """Prévient une fois par levée, si l'écart dure."""
        if not self._room_problem():
            if self._room_alert:
                self._room_alert()
                self._room_alert = None
        elif not self._room_alert:
            self._room_alert = async_track_point_in_time(
                self.hass, self._on_room_alert, dt_util.utcnow() + timedelta(minutes=ROOM_ALERT_MINUTES)
            )

    @callback
    def _on_room_alert(self, _: datetime) -> None:
        self._room_alert = None
        if not (key := self._room_problem()):
            return
        self.batch["room_alert"] = key
        self.store.async_delay_save(self._data, 1)
        temp = f"{self.room_temp:g}".replace(".", ",")
        advice = (
            "La pâte va lever plus vite : place-la au frais ou avance l'étape suivante."
            if self.room_temp > ROOM_RANGE[1] else
            "La pâte va lever plus lentement : place-la au chaud ou laisse-lui plus de temps."
        )
        self._notify(f"🌡️ Cuisine à {temp} °C", advice, f"{DOMAIN}_room")

    # --- rappels ------------------------------------------------------------------------------------------------

    @callback
    def _schedule(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None
        if not self.batch:
            return
        now = dt_util.utcnow()
        pending = [s for s in self.plan if s["key"] not in self.batch["notified"] and not s["done_at"]]
        due = [s for s in pending if s["at"] <= now]
        if due:
            # Après un redémarrage, seule la dernière étape échue est annoncée.
            self.batch["notified"].extend(s["key"] for s in due)
            self.store.async_delay_save(self._data, 1)
            self._announce(due[-1])
        if later := [s for s in pending if s["at"] > now]:
            self._timer = async_track_point_in_time(self.hass, self._on_time, later[0]["at"])

    @callback
    def _on_time(self, _: datetime) -> None:
        self._timer = None
        self._schedule()
        self._refresh()

    @callback
    def _announce(self, step: dict[str, Any]) -> None:
        assert self.batch
        batch_id = self.batch["id"]
        self.hass.bus.async_fire(EVENT_STEP, {
            "step": step["key"], "name": step["name"], "text": step["text"],
            "recipe": self.batch["recipe"]["name"],
        })
        items = ", ".join(f"{i['name'].lower()} {i['qty']}" for i in step["items"])
        self._notify(
            f"🍕 {step['name']}", f"{items}\n{step['text']}" if items else step["text"], DOMAIN,
            [
                {"action": f"{ACTION_DONE}|{batch_id}|{step['key']}", "title": "C'est fait"},
                {"action": f"{ACTION_SNOOZE}|{batch_id}|{step['key']}", "title": f"Rappel {SNOOZE_MINUTES} min"},
            ],
        )

    @callback
    def _notify(self, title: str, message: str, tag: str, actions: list[dict[str, str]] | None = None) -> None:
        data: dict[str, Any] = {
            "tag": tag, "ttl": 0, "priority": "high", "push": {"interruption-level": "time-sensitive"},
        }
        if actions:
            data["actions"] = actions
        payload = {"title": title, "message": message, "data": data}
        for target in self.option(CONF_NOTIFY):
            service = target.removeprefix("notify.")
            if self.hass.services.has_service("notify", service):
                self.hass.async_create_task(self._async_notify(service, payload))
            else:
                _LOGGER.warning("Service notify.%s introuvable, rappel non envoyé", service)

    async def _async_notify(self, service: str, payload: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call("notify", service, payload, blocking=True)
        except Exception:  # noqa: BLE001 - un téléphone injoignable ne doit pas bloquer la fournée
            _LOGGER.exception("Échec du rappel via notify.%s", service)

    @callback
    def _on_action(self, event: Event) -> None:
        action, _, rest = str(event.data.get("action", "")).partition("|")
        batch_id, _, key = rest.partition("|")
        if action not in (ACTION_DONE, ACTION_SNOOZE) or not self.batch or self.batch["id"] != batch_id:
            return
        if action == ACTION_DONE:
            if key in {s["key"] for s in self.plan}:
                self.step_done(key)
            return
        if self._snooze:
            self._snooze()

        @callback
        def _again(_: datetime) -> None:
            self._snooze = None
            if step := next((s for s in self.plan if s["key"] == key and not s["done_at"]), None):
                self._announce(step)

        self._snooze = async_track_point_in_time(
            self.hass, _again, dt_util.utcnow() + timedelta(minutes=SNOOZE_MINUTES)
        )

    @callback
    def _room_changed(self, _: Event) -> None:
        self._check_room()
        self._refresh()
