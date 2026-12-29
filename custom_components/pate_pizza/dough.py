"""Calculs de pâte : quantités, température d'eau, planning. Aucun lien avec Home Assistant."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

BIGA, POOLISH, DIRECT = "biga", "poolish", "directe"
METHODS = [BIGA, POOLISH, DIRECT]
DRY, FRESH = "seche", "fraiche"
YEASTS = [DRY, FRESH]

# champ: (mini, maxi)
LIMITS: dict[str, tuple[float, float]] = {
    "balls": (1, 40),
    "ball_weight": (100, 1000),
    "hydration": (50, 100),
    "salt": (0, 5),
    "oil": (0, 10),
    "pref_pct": (10, 100),
    "pref_hydration": (40, 120),
    "yeast_pct": (0.01, 5),
    "bassinage": (0, 30),
    "pref_h": (1, 72),
    "bulk_h": (0, 96),
    "point_h": (0, 12),
    "pref_cold_h": (0, 72),
    "ball_rest_h": (0, 6),
    "ball_cold_h": (0, 96),
    "proof_h": (1, 24),
    "preheat_min": (0, 120),
}

# Champs ajoutés après la 1.0 : valeurs neutres pour les recettes déjà enregistrées.
NEUTRAL: dict[str, Any] = {
    "point_h": 0, "pref_cold_h": 0, "ball_rest_h": 0, "ball_cold_h": 0, "yeast_auto": False, "guide": "",
}

_COMMON = {
    **NEUTRAL, "balls": 3, "ball_weight": 250, "yeast": DRY, "method": DIRECT, "hydration": 65, "salt": 2.5,
    "pref_pct": 50, "pref_hydration": 50, "pref_h": 18, "bassinage": 0, "bulk_h": 0, "point_h": 2, "preheat_min": 45,
}

# Proportions et durées : e-book d'Aymeric Provence (directes), protocole de monfournil.fr (biga).
PRESETS: dict[str, dict[str, Any]] = {
    "directe_24h_froid": {
        **_COMMON, "name": "Direct 24h à TC", "oil": 2.5, "yeast_pct": 0.25, "ball_cold_h": 24, "proof_h": 2,
    },
    "directe_ambiante": {
        **_COMMON, "name": "Direct 6 à 8h à TA", "oil": 2.4, "yeast_pct": 0.29, "yeast_auto": True,
        "proof_h": 5,
    },
    "mode_pizzaiolo": {
        **_COMMON, "name": "Biga 35% 48h", "method": BIGA, "oil": 2.5, "pref_pct": 35,
        "pref_hydration": 45.2, "yeast_pct": 1.06, "pref_h": 3, "pref_cold_h": 20, "point_h": 0.75,
        "ball_rest_h": 0.75, "ball_cold_h": 24, "proof_h": 3, "guide": "monfournil",
    },
}
DEFAULT_PRESET = "directe_24h_froid"

# Levure et durées reprises quand on change de méthode : 1 % de levure convient à une biga, pas à une pâte directe.
_BY_METHOD = [
    "pref_pct", "pref_hydration", "yeast_pct", "yeast_auto", "pref_h", "pref_cold_h", "point_h", "bulk_h",
    "ball_rest_h", "ball_cold_h", "proof_h", "guide",
]
METHOD_DEFAULTS: dict[str, dict[str, Any]] = {
    BIGA: {key: PRESETS["mode_pizzaiolo"][key] for key in _BY_METHOD},
    DIRECT: {key: PRESETS["directe_24h_froid"][key] for key in _BY_METHOD},
    POOLISH: {
        **{key: _COMMON[key] for key in _BY_METHOD if key in _COMMON}, "pref_pct": 30, "pref_hydration": 100,
        "yeast_pct": 0.3, "pref_h": 15, "point_h": 0, "proof_h": 5,
    },
}
CUSTOM_NAMES = {BIGA: "Biga personnalisée", POOLISH: "Poolish personnalisé", DIRECT: "Direct personnalisé"}

# Levure fraîche (% de la farine) selon la température ambiante, pour 6 à 8 h.
YEAST_BY_TEMP = [(15, 0.394), (20, 0.293), (25, 0.234)]
FRIDGE_TEMP = 4
BASE_TEMP = 60  # eau = 60 - farine - air - échauffement du pétrin

# Chaleur massique de la farine rapportée à celle de l'eau.
CP_FLOUR = 0.42


class DoughError(ValueError):
    """Recette impossible."""


def check(recipe: dict[str, Any]) -> None:
    """Refuse une recette hors limites ou dont le préferment contient trop d'eau."""
    if recipe["method"] not in METHODS or recipe["yeast"] not in YEASTS:
        raise DoughError("Méthode ou levure inconnue")
    for key, (low, high) in LIMITS.items():
        if not low <= float(recipe[key]) <= high:
            raise DoughError(f"{key} doit être compris entre {low} et {high}")
    if recipe["method"] != DIRECT and recipe["pref_pct"] * recipe["pref_hydration"] / 100 > recipe["hydration"]:
        raise DoughError("Le préferment contient déjà plus d'eau que l'hydratation totale demandée")


def auto_yeast(room: float) -> float:
    """Dose interpolée entre les températures connues, bornée aux extrêmes."""
    low = YEAST_BY_TEMP[0]
    if room <= low[0]:
        return low[1]
    for high in YEAST_BY_TEMP[1:]:
        if room <= high[0]:
            return round(low[1] + (high[1] - low[1]) * (room - low[0]) / (high[0] - low[0]), 3)
        low = high
    return low[1]


def quantities(recipe: dict[str, Any], dry_divisor: float) -> dict[str, float]:
    """Masses en grammes. La levure est donnée en % (fraîche) de la farine du préferment, ou totale en directe."""
    share = 0 if recipe["method"] == DIRECT else recipe["pref_pct"] / 100
    yeast_ratio = recipe["yeast_pct"] / 100 / (dry_divisor if recipe["yeast"] == DRY else 1)
    yeast_total_ratio = yeast_ratio * (share or 1)
    mass = recipe["balls"] * recipe["ball_weight"]
    flour = mass / (1 + (recipe["hydration"] + recipe["salt"] + recipe["oil"]) / 100 + yeast_total_ratio)
    water = flour * recipe["hydration"] / 100
    pref_flour = flour * share
    pref_water = pref_flour * recipe["pref_hydration"] / 100
    final_water = max(0.0, water - pref_water)
    held = min(final_water, water * recipe["bassinage"] / 100)
    return {
        "total": round(mass),
        "flour": round(flour, 1),
        "water": round(water, 1),
        "salt": round(flour * recipe["salt"] / 100, 1),
        "oil": round(flour * recipe["oil"] / 100, 1),
        "yeast": round(flour * yeast_total_ratio, 2),
        "pref_flour": round(pref_flour, 1),
        "pref_water": round(pref_water, 1),
        "final_flour": round(flour - pref_flour, 1),
        "final_water": round(final_water, 1),
        "held_water": round(held, 1),
    }


def _dry_heat(recipe: dict[str, Any], qty: dict[str, float], room: float) -> tuple[float, float]:
    """Masse (équivalent eau) et chaleur de tout ce qui n'est pas l'eau du pétrissage."""
    pref_mass = qty["pref_flour"] * CP_FLOUR + qty["pref_water"]
    flour_mass = qty["final_flour"] * CP_FLOUR
    cold = recipe["method"] != DIRECT and recipe["pref_cold_h"] > 0
    return pref_mass + flour_mass, pref_mass * (FRIDGE_TEMP if cold else room) + flour_mass * room


def friction_from(
    recipe: dict[str, Any], qty: dict[str, float], room: float, water: float, dough_temp: float
) -> float:
    """Degrés apportés par le pétrin, déduits de la pâte mesurée."""
    others, heat = _dry_heat(recipe, qty, room)
    mix = (heat + qty["final_water"] * water) / (others + qty["final_water"])
    return round(dough_temp - mix, 1)


def ambient_after(recipe: dict[str, Any], key: str) -> bool:
    """La pâte attend-elle à température ambiante après cette étape ?"""
    if key == "boulage":
        return recipe["ball_cold_h"] <= 0 or recipe["ball_rest_h"] > 0
    return key in ("preferment", "petrissage", "sortie")


# Minutes de travail normales entre l'heure prévue d'une étape et « C'est fait ».
WORK_MINUTES = {"preferment": 15, "petrissage": 30, "boulage": 15}
_COLD_LEFT = {
    "preferment": ["pref_cold_h", "bulk_h", "ball_cold_h"], "petrissage": ["bulk_h", "ball_cold_h"],
    "boulage": ["ball_cold_h"],
}


def cold_to_shorten(recipe: dict[str, Any], key: str, hours: float) -> str | None:
    """Le plus long passage au frigo à venir qui peut absorber ce retard sans perdre plus de 30 %."""
    fields = [f for f in _COLD_LEFT.get(key, []) if recipe[f] > 0 and recipe[f] - hours >= 0.7 * recipe[f]]
    return max(fields, key=lambda f: recipe[f], default=None)


def water_temps(
    recipe: dict[str, Any], qty: dict[str, float], room: float, target: float, friction: float, measured: bool = False
) -> dict[str, Any]:
    """Température d'eau du préferment et du pétrissage (farine supposée à température ambiante).

    Une pâte directe suit la règle des 60 tant que l'échauffement du pétrin n'a pas été mesuré.
    """
    pref = None
    if recipe["method"] == BIGA:
        # Départ à température ambiante puis frigo : eau à 20 °C ; sinon règle de Giorilli.
        pref = 20 if recipe["pref_cold_h"] > 0 else 55 - 2 * room
    elif recipe["method"] == POOLISH:
        pref = room
    if recipe["method"] == DIRECT and not measured:
        knead = BASE_TEMP - 2 * room - friction
        return {"pref": None, "knead": round(min(40.0, max(2.0, knead))), "too_warm": knead < 2}
    # Bilan thermique : tout ce qui n'est pas l'eau ajoutée est à température ambiante, sauf un préferment sorti du frigo.
    others, heat = _dry_heat(recipe, qty, room)
    knead = None
    if qty["final_water"] > 0:
        knead = ((target - friction) * (others + qty["final_water"]) - heat) / qty["final_water"]
    clamp = lambda t: None if t is None else round(min(40.0, max(2.0, t)))  # noqa: E731
    return {
        "pref": clamp(pref),
        "knead": clamp(knead),
        "too_warm": knead is not None and knead < 2,
    }


def _g(value: float) -> str:
    text = f"{value:.2f}" if value < 10 else f"{value:.0f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text.replace('.', ',')} g"


def _hours(value: float) -> str:
    minutes = round(value * 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" + (f" {minutes % 60:02d}" if minutes % 60 else "")


def build_plan(
    recipe: dict[str, Any], qty: dict[str, float], temps: dict[str, Any], bake_at: datetime, target: float
) -> list[dict[str, Any]]:
    """Étapes calculées à rebours depuis l'heure de cuisson."""
    yeast_name = "Levure sèche" if recipe["yeast"] == DRY else "Levure fraîche"
    out_at = bake_at - timedelta(hours=recipe["proof_h"])
    rest_h = recipe["ball_rest_h"] if recipe["ball_cold_h"] > 0 else 0
    balls_in_at = out_at - timedelta(hours=recipe["ball_cold_h"])
    shape_at = balls_in_at - timedelta(hours=rest_h)
    steps: list[dict[str, Any]] = []

    def add(key: str, name: str, at: datetime, text: str, items: list[tuple[str, float]] | None = None) -> None:
        at = (at + timedelta(milliseconds=500)).replace(microsecond=0)
        steps.append({
            "key": key, "name": name, "at": at, "text": text,
            "items": [{"name": n, "qty": _g(q)} for n, q in items or [] if q > 0],
        })

    cold_at = shape_at - timedelta(hours=recipe["bulk_h"]) if recipe["bulk_h"] > 0 else None
    knead_at = (cold_at or shape_at) - timedelta(hours=_knead_to_next(recipe))

    direct = recipe["method"] == DIRECT
    if not direct:
        biga = recipe["method"] == BIGA
        cold_h = recipe["pref_cold_h"]
        place = "entre 20 et 22 °C" if cold_h > 0 else "idéalement vers 18 °C"
        add(
            "preferment", "Préparer la biga" if biga else "Préparer le poolish",
            knead_at - timedelta(hours=recipe["pref_h"] + cold_h),
            (
                f"Eau à {temps['pref']} °C. Mélanger juste assez pour mouiller la farine : de gros grumeaux, "
                f"pas une pâte lisse. Couvrir et laisser {_hours(recipe['pref_h'])}, {place}."
                if biga else
                f"Eau à {temps['pref']} °C. Mélanger sans grumeaux, couvrir et laisser "
                f"{_hours(recipe['pref_h'])} à température ambiante."
            ),
            [("Farine", qty["pref_flour"]), ("Eau", qty["pref_water"]), (yeast_name, qty["yeast"])],
        )
        if cold_h > 0:
            add("preferment_frigo", f"Mettre {'la biga' if biga else 'le poolish'} au frigo",
                knead_at - timedelta(hours=cold_h),
                f"Bien fermer, {_hours(cold_h)} à 4 °C, puis utiliser dès la sortie du frigo.")

    first_water = qty["final_water"] - qty["held_water"]
    waters = [("Eau", first_water), ("Eau de bassinage", qty["held_water"])]
    if direct:
        knead_items = [("Farine", qty["final_flour"]), ("Sel", qty["salt"]), *waters, (yeast_name, qty["yeast"])]
    else:
        pref_mass = qty["pref_flour"] + qty["pref_water"] + qty["yeast"]
        knead_items = [("Biga" if recipe["method"] == BIGA else "Poolish", pref_mass),
                       ("Farine", qty["final_flour"]), *waters, ("Sel", qty["salt"])]
    knead_items.append(("Huile d'olive" if direct else "Huile", qty["oil"]))

    parts = [f"Eau à {temps['knead']} °C."] if temps["knead"] is not None else []
    oil = qty["oil"] > 0
    guided = recipe["guide"] == "monfournil" and recipe["method"] == BIGA
    if direct:
        parts.append("Vitesse 1, environ 3 min : farine et sel, puis l'eau avec la levure"
                     + (", l'huile en dernier." if oil else "."))
        parts.append("Vitesse 2, 10 à 15 min.")
    elif guided:
        parts.append("Un fond d'eau dans le pétrin, puis la biga en morceaux et la farine. Vitesse 1, 10 à 15 min : "
                     "verser le reste de l'eau peu à peu, puis le sel" + (" et enfin l'huile." if oil else "."))
    else:
        parts.append("Vitesse 1 pour amalgamer, sel ensuite, puis vitesse 2.")
    if qty["held_water"] > 0:
        parts.append("Quand la pâte se tient, verser l'eau de bassinage en filet.")
    if oil and not direct and not guided:
        parts.append("Huile à la fin.")
    parts.append(f"Arrêter dès {target:g} °C à cœur.")
    if recipe["point_h"] > 0:
        parts.append(("Reposer 10 min couvert, tendre la pâte en boule, puis la laisser couverte "
                      if direct else "Mettre en boule et laisser couvert ")
                     + f"{_hours(recipe['point_h'])} entre 19 et 24 °C.")
    add("petrissage", "Pétrir", knead_at, " ".join(parts), knead_items)
    if cold_at:
        add("frigo", "Mettre la masse au frigo", cold_at,
            f"Bac légèrement huilé et fermé, {_hours(recipe['bulk_h'])} à 4 °C.")
    cut = (f"{'Sortir la pâte du frigo et diviser' if cold_at else 'Diviser'} en {recipe['balls']:g} pâtons de "
           f"{recipe['ball_weight']:g} g. ")
    cold = f"{_hours(recipe['ball_cold_h'])} couvert entre 4 et 6 °C."
    if rest_h > 0:
        add("boulage", "Bouler", shape_at, f"{cut}Bouler sans dégazer, puis laisser {_hours(rest_h)} couvert.")
        add("patons_frigo", "Mettre les pâtons au frigo", balls_in_at, cold)
    elif recipe["ball_cold_h"] > 0:
        add("boulage", "Bouler et mettre au frigo", shape_at,
            f"{cut}Bouler sans dégazer, puis {cold}")
    if recipe["ball_cold_h"] > 0:
        add("sortie", "Sortir les pâtons du frigo", out_at,
            f"Laisser revenir à température ambiante, couvert, {_hours(recipe['proof_h'])} environ.")
    else:
        add("boulage", "Bouler", shape_at,
            f"{cut}Bien serrer, puis apprêt couvert {_hours(recipe['proof_h'])} à température ambiante.")
    if recipe["preheat_min"] > 0:
        add("prechauffage", "Allumer le four", bake_at - timedelta(minutes=recipe["preheat_min"]),
            "Préchauffer la pierre et sortir les garnitures.")
    add("cuisson", "Cuire les pizzas", bake_at, "Étaler du centre vers le bord sans écraser la corniche. À table !")
    steps.sort(key=lambda step: step["at"])  # tri stable : utile si le préchauffage dépasse l'apprêt
    return steps


def _knead_to_next(recipe: dict[str, Any]) -> float:
    """Du début du pétrissage à la mise au froid ou au boulage."""
    if recipe["point_h"] > 0:
        return 0.5 + recipe["point_h"]
    return 0.75 if recipe["bulk_h"] > 0 else 1


def total_hours(recipe: dict[str, Any]) -> float:
    """Durée entre la première étape et la cuisson."""
    hours = _knead_to_next(recipe) + recipe["bulk_h"] + recipe["ball_cold_h"] + recipe["proof_h"]
    if recipe["ball_cold_h"] > 0:
        hours += recipe["ball_rest_h"]
    return hours + (0 if recipe["method"] == DIRECT else recipe["pref_h"] + recipe["pref_cold_h"])
