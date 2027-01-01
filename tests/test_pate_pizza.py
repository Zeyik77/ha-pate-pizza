"""Tests dans un vrai cœur Home Assistant."""
from datetime import timedelta

import json
from pathlib import Path

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service
from homeassistant.setup import async_setup_component
from custom_components.pate_pizza import dough
from custom_components.pate_pizza.const import CARD_FILE, VERSION

D = "pate_pizza"
BIGA = {**dough.PRESETS[dough.DEFAULT_PRESET], **dough.NEUTRAL, "name": "Napolitaine contemporaine 75 % biga", "method": "biga", "hydration": 70,
        "pref_pct": 75, "yeast_pct": 1, "bassinage": 10, "pref_h": 20, "bulk_h": 21, "proof_h": 5, "balls": 4}
RECIPES = {**dough.PRESETS, "biga": BIGA}
S = "sensor.pate_a_pizza_prochaine_etape"

@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    yield

@pytest.fixture
async def entry(hass):
    hass.config.language = "fr"
    await hass.config.async_set_time_zone("Europe/Paris")
    hass.states.async_set("sensor.cuisine", "21.5", {"unit_of_measurement": "°C"})
    e = MockConfigEntry(domain=D, title="Pâte à pizza", options={"notify": ["notify.mobile_app_tel"], "room_sensor": "sensor.cuisine"})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e

async def call(hass, name, /, **data):
    await hass.services.async_call(D, name, data, blocking=True)
    await hass.async_block_till_done()

@pytest.mark.parametrize("key", RECIPES)
@pytest.mark.parametrize("yeast", dough.YEASTS)
def test_mass_balance(key, yeast):
    r = {**RECIPES[key], "yeast": yeast}
    dough.check(r)
    q = dough.quantities(r, 2)
    assert q["flour"] + q["water"] + q["salt"] + q["oil"] + q["yeast"] == pytest.approx(r["balls"] * 250, abs=0.3)
    assert q["water"] / q["flour"] == pytest.approx(r["hydration"] / 100, abs=0.001)
    assert q["pref_flour"] + q["final_flour"] == pytest.approx(q["flour"], abs=0.2)
    assert q["pref_water"] + q["final_water"] == pytest.approx(q["water"], abs=0.2)

def test_plan_order():
    bake = dt_util.utcnow().replace(microsecond=0)
    for r in RECIPES.values():
        q = dough.quantities(r, 2)
        p = dough.build_plan(r, q, dough.water_temps(r, q, 20, 24, 6), bake, 24)
        assert p[-1]["at"] == bake
        assert (bake - p[0]["at"]) == timedelta(hours=dough.total_hours(r))

async def test_flow(hass):
    async_mock_service(hass, "notify", "mobile_app_x")
    r = await hass.config_entries.flow.async_init(D, context={"source": "user"})
    assert r["type"] == "form"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry" and r["options"]["dry_divisor"] == 2
    await hass.async_block_till_done()
    o = await hass.config_entries.options.async_init(r["result"].entry_id)
    o = await hass.config_entries.options.async_configure(o["flow_id"], {"notify": ["notify.mobile_app_x"], "friction": 9})
    assert o["type"] == "create_entry"
    await hass.async_block_till_done()
    assert r["result"].runtime_data.option("friction") == 9

async def test_batch(hass, entry, freezer):
    assert hass.states.get(S).state == "aucune"
    notif = async_mock_service(hass, "notify", "mobile_app_tel")
    await call(hass, "set_recipe", balls=4)
    await call(hass, "start")
    assert hass.states.get(S).state == "petrissage"
    with pytest.raises(ServiceValidationError):
        await call(hass, "start")
    m = entry.runtime_data
    for i, step in enumerate(list(m.plan)):
        freezer.move_to(step["at"] + timedelta(seconds=1)); async_fire_time_changed(hass); await hass.async_block_till_done()
        assert len(notif) == i + 1, step["key"]
        assert step["name"] in notif[-1].data["title"]
        if step["key"] == "petrissage":
            hass.bus.async_fire("mobile_app_notification_action", {"action": notif[-1].data["data"]["actions"][1]["action"]})
            await hass.async_block_till_done()
            freezer.tick(601); async_fire_time_changed(hass); await hass.async_block_till_done()
            assert step["name"] in notif.pop().data["title"]
        hass.bus.async_fire("mobile_app_notification_action", {"action": notif[-1].data["data"]["actions"][0]["action"]})
        await hass.async_block_till_done()
    assert hass.states.get(S).state == "a_noter"
    await call(hass, "finish", rating=4, notes="Bords moelleux")
    assert hass.states.get(S).state == "aucune"
    j = hass.states.get(S).attributes["journal"]
    assert j[0]["rating"] == 4 and j[0]["recipe"]["balls"] == 4
    await call(hass, "reuse", id=j[0]["id"])
    # expired bake time refused, then reset
    with pytest.raises(ServiceValidationError):
        await call(hass, "start")
    await call(hass, "set_bake_time"); await call(hass, "start")

async def test_reload_undo_shift(hass, entry):
    await call(hass, "start"); await call(hass, "step_done"); await call(hass, "step_done"); await call(hass, "step_undo")
    assert hass.states.get(S).state == "boulage"
    old = entry.runtime_data.bake_at
    await hass.services.async_call("datetime", "set_value", {"entity_id": "datetime.pate_a_pizza_heure_de_cuisson", "datetime": (old + timedelta(hours=2)).isoformat()}, blocking=True)
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert hass.states.get(S).state == "boulage"
    assert entry.runtime_data.bake_at == old + timedelta(hours=2)
    ev = await hass.services.async_call("calendar", "get_events", {"entity_id": "calendar.pate_a_pizza_etapes", "duration": {"days": 9}}, blocking=True, return_response=True)
    assert len(ev["calendar.pate_a_pizza_etapes"]["events"]) == 5
    await call(hass, "cancel"); assert hass.states.get(S).state == "aucune"

async def test_recipes(hass, entry):
    with pytest.raises(ServiceValidationError):
        await call(hass, "set_recipe", method="biga", pref_pct=100, pref_hydration=80)
    await call(hass, "set_recipe", balls=5); assert "modifiée" not in entry.runtime_data.recipe["name"]
    await call(hass, "set_recipe", hydration=67); await call(hass, "set_recipe", salt=3)
    assert entry.runtime_data.recipe["name"].count("modifiée") == 1
    await call(hass, "save_recipe", name="Essai 67")
    k = [p for p in hass.states.get(S).attributes["presets"] if p["custom"]][0]["key"]
    await call(hass, "set_recipe", preset="directe_ambiante"); await call(hass, "set_recipe", preset=k)
    assert entry.runtime_data.recipe["hydration"] == 67
    await call(hass, "delete_recipe", key=k)
    hass.states.async_set("sensor.cuisine", "unavailable"); await hass.async_block_till_done()
    assert hass.states.get(S).attributes["room_temp"] == 20

async def test_card(hass, entry, hass_client):
    assert await async_setup_component(hass, "lovelace", {}); await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    res = hass.data["lovelace"].resources
    urls = [i["url"] for i in res.async_items()]
    assert len(urls) == 1 and urls[0].startswith(f"/pate_pizza/pate-pizza-card.js?v={VERSION}-")
    c = await hass_client(); assert (await c.get("/pate_pizza/pate-pizza-card.js")).status == 200
    await hass.config_entries.async_remove(entry.entry_id); await hass.async_block_till_done()
    assert not res.async_items()


def test_versions():
    """La même version partout, sinon le navigateur garde l'ancienne carte."""
    root = Path(__file__).parents[1] / "custom_components" / D
    version = json.loads((root / "manifest.json").read_text())["version"]
    assert version == VERSION
    assert f'const VERSION = "{version}";' in (root / "frontend" / CARD_FILE).read_text()


def test_ebook_figures():
    """Chiffres de l'e-book pour 188 g de farine."""
    for key, room, yeast, oil in (("directe_24h_froid", 20, 0.47, 4.7), ("directe_ambiante", 15, 0.74, 4.5),
                                  ("directe_ambiante", 20, 0.55, 4.5), ("directe_ambiante", 25, 0.44, 4.5)):
        r = {**dough.PRESETS[key], "yeast": "fraiche"}
        if r["yeast_auto"]:
            r["yeast_pct"] = dough.auto_yeast(room)
        q = dough.quantities(r, 2)
        k = 188 / q["flour"]
        assert q["yeast"] * k == pytest.approx(yeast, abs=0.01)
        assert q["salt"] * k == pytest.approx(4.7, abs=0.05)
        assert q["oil"] * k == pytest.approx(oil, abs=0.05)
        assert q["water"] * k == pytest.approx(122, abs=0.5)
        assert dough.water_temps(r, q, room, 24, 5)["knead"] == 60 - 2 * room - 5


async def test_auto_yeast(hass, entry):
    m = entry.runtime_data
    await call(hass, "set_recipe", preset="directe_ambiante")
    first = m.quantities["yeast"]
    hass.states.async_set("sensor.cuisine", "16", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    colder = m.quantities["yeast"]
    assert colder > first
    await call(hass, "set_bake_time")
    await call(hass, "start")
    hass.states.async_set("sensor.cuisine", "25", {"unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    assert m.quantities["yeast"] == colder  # figée pendant la fournée
    await call(hass, "cancel")
    await call(hass, "set_recipe", yeast_pct=0.3)
    assert m.recipe["yeast_auto"] is False


async def test_upgrade_from_1_0(hass, hass_storage):
    old = {k: v for k, v in BIGA.items() if k not in dough.NEUTRAL}
    e = MockConfigEntry(domain=D, entry_id="abc", options={})
    hass_storage["pate_pizza.abc"] = {"version": 1, "minor_version": 1, "key": "pate_pizza.abc", "data": {
        "recipe": old, "saved": {"perso_1": {**old, "name": "Ma biga"}}, "batch": None,
        "bake_at": dt_util.utcnow().isoformat(),
        "journal": [{"id": "j1", "date": dt_util.utcnow().isoformat(), "recipe": old, "rating": 4, "notes": "", "room": 20}]}}
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    m = e.runtime_data
    assert m.recipe["name"] == "Direct 24h à TC" and m.recipe["balls"] == 4
    assert m.bake_at > dt_util.utcnow()
    await call(hass, "reuse", id="j1")
    assert m.recipe["method"] == "biga"
    assert await hass.config_entries.async_reload(e.entry_id)  # une biga reprise ensuite reste en place
    assert e.runtime_data.recipe["method"] == "biga"
    assert "perso_1" in e.runtime_data.saved


async def test_renamed_from_1_1(hass, hass_storage):
    old = {**dough.PRESETS["directe_24h_froid"], "name": "Directe 24 h au froid (modifiée)", "hydration": 63}
    e = MockConfigEntry(domain=D, entry_id="abc", options={})
    hass_storage["pate_pizza.abc"] = {"version": 1, "minor_version": 1, "key": "pate_pizza.abc", "data": {
        "recipe": old, "saved": {}, "batch": None, "presets": 2, "bake_at": dt_util.utcnow().isoformat(),
        "journal": [{"id": "j1", "date": dt_util.utcnow().isoformat(), "recipe": {**old, "name": "Directe 24 h au froid"},
                     "rating": 4, "notes": "", "room": 20}]}}
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    m = e.runtime_data
    assert m.recipe["name"] == "Direct 24h à TC (modifiée)" and m.recipe["hydration"] == 63
    assert m.journal[0]["recipe"]["name"] == "Direct 24h à TC"


def test_mon_fournil():
    """Chiffres de la page, pour 6 pâtons (1840 g annoncés)."""
    r = {**dough.PRESETS["mode_pizzaiolo"], "yeast": "fraiche", "balls": 1, "ball_weight": 1000}
    q = dough.quantities(r, 2)
    k = 1080 / q["flour"]
    for key, value, tol in (("pref_flour", 378, 1), ("pref_water", 171, 1), ("yeast", 4, 0.05), ("final_flour", 702, 1),
                            ("final_water", 531, 1), ("salt", 27, 0.2), ("oil", 27, 0.2)):
        assert q[key] * k == pytest.approx(value, abs=tol), key
    temps = dough.water_temps(r, q, 21, 24, 5)
    assert temps["pref"] == 20 and 22 <= temps["knead"] <= 32
    bake = dt_util.utcnow().replace(microsecond=0)
    plan = dough.build_plan(r, q, temps, bake, 24)
    assert [(s["key"], (bake - s["at"]).total_seconds() / 3600) for s in plan] == [
        ("preferment", 52), ("preferment_frigo", 49), ("petrissage", 29), ("boulage", 27.75), ("patons_frigo", 27),
        ("sortie", 3), ("prechauffage", 0.75), ("cuisson", 0)]


async def test_renamed_from_1_2(hass, hass_storage):
    old = {**dough.PRESETS["mode_pizzaiolo"], "name": "Mode pizzaiolo activé (biga)"}
    e = MockConfigEntry(domain=D, entry_id="abc", options={})
    hass_storage["pate_pizza.abc"] = {"version": 1, "minor_version": 1, "key": "pate_pizza.abc", "data": {
        "recipe": old, "saved": {}, "presets": 2, "bake_at": dt_util.utcnow().isoformat(), "journal": [],
        "batch": {"id": "b", "started_at": dt_util.utcnow().isoformat(), "recipe": old, "done": {}, "notified": []}}}
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    assert e.runtime_data.recipe["name"] == e.runtime_data.batch["recipe"]["name"] == "Biga 35% 48h"


async def test_change_method(hass, entry):
    m = entry.runtime_data
    await call(hass, "set_recipe", hydration=68, balls=4)
    for method, yeast, name in (("biga", 1.06, "Biga personnalisée"), ("poolish", 0.3, "Poolish personnalisé"),
                                ("directe", 0.25, "Direct personnalisé")):
        await call(hass, "set_recipe", method=method)
        assert (m.recipe["yeast_pct"], m.recipe["name"]) == (yeast, name)
        assert (m.recipe["hydration"], m.recipe["balls"]) == (68, 4)
        assert m.plan[-1]["at"] - m.plan[0]["at"] == timedelta(hours=dough.total_hours(m.recipe))
        await call(hass, "set_recipe", salt=2.6)
        assert m.recipe["name"] == name
        await call(hass, "set_recipe", salt=2.5)
    await call(hass, "set_recipe", method="biga", yeast_pct=0.5)
    assert m.recipe["yeast_pct"] == 0.5


def test_friction_round_trip():
    """La valeur déduite d'une mesure redonne la température visée à la fournée suivante."""
    for r in RECIPES.values():
        q = dough.quantities(r, 2)
        first = dough.water_temps(r, q, 21, 24, 5)["knead"]
        found = dough.friction_from(r, q, 21, first, 25.5)
        again = dough.water_temps(r, q, 21, 24, found, measured=True)["knead"]
        assert dough.friction_from(r, q, 21, again, 24) == pytest.approx(found, abs=0.4)


async def test_dough_temp(hass, entry):
    m = entry.runtime_data
    await call(hass, "start")
    with pytest.raises(ServiceValidationError):
        await call(hass, "set_dough_temp", temperature=25)
    await call(hass, "step_done")
    water = m.water_temps["knead"]
    await call(hass, "set_dough_temp", temperature=26)
    first = m.friction
    assert m.friction_measured and m.water_temps["knead"] == water  # figée pour la fournée en cours
    await call(hass, "set_dough_temp", temperature=24)
    assert m.friction == pytest.approx(first - 2) and m.learned["count"] == 1
    with pytest.raises(ServiceValidationError):
        await call(hass, "set_dough_temp", temperature=10)
    await call(hass, "step_undo")
    assert m.learned is None
    await call(hass, "step_done")
    await call(hass, "set_dough_temp", temperature=24)
    await call(hass, "finish", rating=4, flour="Nuvola", crumb=3, bake_seconds=90, photo="a" * 32)
    j = hass.states.get(S).attributes["journal"][0]
    assert (j["dough_temp"], j["flour"], j["crumb"], j["bake_seconds"]) == (24, "Nuvola", 3, 90)
    assert "taste" not in j
    hass.config_entries.async_update_entry(entry, options={**entry.options, "friction": 7})
    await hass.async_block_till_done()
    assert not entry.runtime_data.friction_measured and entry.runtime_data.friction == 7


async def test_delay(hass, entry, freezer):
    m = entry.runtime_data
    await call(hass, "start")
    bake = m.bake_at
    freezer.move_to(m.plan[0]["at"] + timedelta(minutes=30))
    await call(hass, "step_done")
    assert m.delay is None  # durée normale du pétrissage
    await call(hass, "step_undo")
    freezer.tick(3600)
    await call(hass, "step_done")
    assert m.delay == {"minutes": 60, "cold": "ball_cold_h", "cold_h": 24}
    before = m.next_step["at"]
    await call(hass, "adjust", mode="frigo")
    assert m.delay is None and m.bake_at == bake
    assert m.next_step["at"] - before == timedelta(hours=1) and m.batch["recipe"]["ball_cold_h"] == 23
    assert dough.PRESETS["directe_24h_froid"]["ball_cold_h"] == 24 and m.recipe["ball_cold_h"] == 24
    with pytest.raises(ServiceValidationError):
        await call(hass, "adjust", mode="repas")
    await call(hass, "step_done")
    freezer.move_to(m.next_step["at"] + timedelta(minutes=45))
    await call(hass, "step_done")
    assert m.delay["minutes"] == 40 and m.delay["cold"] is None
    await call(hass, "adjust", mode="repas")
    assert m.bake_at - bake == timedelta(minutes=40) and m.delay is None


async def test_timer_and_room(hass, entry, freezer):
    notif = async_mock_service(hass, "notify", "mobile_app_tel")
    m = entry.runtime_data
    await call(hass, "start")
    await call(hass, "timer_start", timer="petrissage", seconds=480)
    freezer.tick(481); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert len(notif) == 1 and "Pétrissage" in notif[0].data["title"] and m.countdown is None
    assert m.timers["petrissage"] == 480
    await call(hass, "timer_start", timer="cuisson"); await call(hass, "timer_stop")
    freezer.tick(100); async_fire_time_changed(hass); await hass.async_block_till_done()
    assert len(notif) == 1
    freezer.move_to(m.plan[0]["at"]); async_fire_time_changed(hass); await hass.async_block_till_done()
    await call(hass, "step_done")
    count = len(notif)
    for value, minutes, expected in (("26", 5, 0), ("22", 11, 0), ("26", 11, 1), ("27", 11, 1)):
        hass.states.async_set("sensor.cuisine", value, {"unit_of_measurement": "°C"})
        await hass.async_block_till_done()
        freezer.tick(minutes * 60 + 1); async_fire_time_changed(hass); await hass.async_block_till_done()
        assert len(notif) == count + expected, value


async def test_photo(hass, entry, hass_client):
    import io
    import aiohttp
    from PIL import Image

    assert await async_setup_component(hass, "image_upload", {})
    buf = io.BytesIO(); Image.new("RGB", (40, 30), "red").save(buf, "JPEG"); buf.seek(0)
    form = aiohttp.FormData(); form.add_field("file", buf, filename="p.jpg", content_type="image/jpeg")
    client = await hass_client()
    photo = (await (await client.post("/api/image/upload", data=form)).json())["id"]
    assert (await client.get(f"/api/image/serve/{photo}/512x512")).status == 200
    await call(hass, "start"); await call(hass, "finish", rating=5, photo=photo)
    await call(hass, "delete_journal", id=entry.runtime_data.journal[0]["id"])
    await hass.async_block_till_done()
    assert (await client.get(f"/api/image/serve/{photo}/512x512")).status == 404


async def test_card_receives_changes(hass, entry, hass_ws_client, freezer):
    """La carte ne reçoit que les différences : chaque changement doit donc y figurer."""
    await async_setup_component(hass, "websocket_api", {})
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "subscribe_entities", "entity_ids": [S]})
    await ws.receive_json()
    seen = dict((await ws.receive_json())["event"]["a"][S]["a"])

    async def act(name, **data):
        await call(hass, name, **data)
        await ws.send_json({"id": act.n, "type": "ping"})
        while (msg := await ws.receive_json())["type"] != "pong":
            diff = msg["event"]["c"][S]
            seen.update(diff.get("+", {}).get("a", {}))
            for key in diff.get("-", {}).get("a", []):
                seen.pop(key)
        act.n += 1
        real = json.loads(json.dumps(dict(hass.states.get(S).attributes), default=str))
        for key, value in real.items():
            assert seen[key] == value, (name, key)

    act.n = 2
    await act("start")
    freezer.move_to(entry.runtime_data.plan[0]["at"] + timedelta(hours=2))
    await act("step_done")
    await act("adjust", mode="frigo")
    await act("set_dough_temp", temperature=25)
    await act("timer_start", timer="petrissage", seconds=480)
    await act("step_done")
    await act("finish", rating=4)
    await act("delete_journal", id=entry.runtime_data.journal[0]["id"])
