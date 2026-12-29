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
    "proof_h": (1, 24),
    "preheat_min": (0, 120),
}

_COMMON = {"balls": 3, "ball_weight": 250, "yeast": DRY, "preheat_min": 45, "proof_h": 5}

PRESETS: dict[str, dict[str, Any]] = {
    "biga_contemporaine": {
        **_COMMON, "name": "Napolitaine contemporaine 75 % biga", "method": BIGA,
        "hydration": 70, "salt": 2.7, "oil": 1, "pref_pct": 75, "pref_hydration": 50,
        "yeast_pct": 1.0, "bassinage": 10, "pref_h": 20, "bulk_h": 21,
    },
    "biga_classique": {
        **_COMMON, "name": "Biga 50 %, nuit au frigo", "method": BIGA,
        "hydration": 70, "salt": 2.7, "oil": 0, "pref_pct": 50, "pref_hydration": 45,
        "yeast_pct": 1.0, "bassinage": 10, "pref_h": 20, "bulk_h": 21,
    },
    "poolish": {
        **_COMMON, "name": "Poolish de la veille", "method": POOLISH,
        "hydration": 68, "salt": 2.7, "oil": 0, "pref_pct": 30, "pref_hydration": 100,
        "yeast_pct": 0.3, "bassinage": 5, "pref_h": 15, "bulk_h": 0,
    },
    "directe_24h": {
        **_COMMON, "name": "Directe 24 h au froid", "method": DIRECT,
        "hydration": 68, "salt": 2.7, "oil": 0, "pref_pct": 50, "pref_hydration": 50,
        "yeast_pct": 0.3, "bassinage": 5, "pref_h": 18, "bulk_h": 24,
    },
}
DEFAULT_PRESET = "biga_contemporaine"
RECIPE_FIELDS = ["name", "method", "yeast", *LIMITS]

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


def water_temps(
    recipe: dict[str, Any], qty: dict[str, float], room: float, target: float, friction: float
) -> dict[str, Any]:
    """Température d'eau du préferment et du pétrissage (farine supposée à température ambiante)."""
    pref = None
    if recipe["method"] == BIGA:
        pref = 55 - 2 * room  # règle de Giorilli
    elif recipe["method"] == POOLISH:
        pref = room
    # Bilan thermique : tout ce qui n'est pas l'eau ajoutée est à température ambiante.
    others = qty["flour"] * CP_FLOUR + qty["pref_water"]
    knead = None
    if qty["final_water"] > 0:
        knead = ((target - friction) * (others + qty["final_water"]) - others * room) / qty["final_water"]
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
    return f"{minutes // 60} h" + (f" {minutes % 60:02d}" if minutes % 60 else "")


def build_plan(
    recipe: dict[str, Any], qty: dict[str, float], temps: dict[str, Any], bake_at: datetime, target: float
) -> list[dict[str, Any]]:
    """Étapes calculées à rebours depuis l'heure de cuisson."""
    yeast_name = "Levure sèche" if recipe["yeast"] == DRY else "Levure fraîche"
    shape_at = bake_at - timedelta(hours=recipe["proof_h"])
    steps: list[dict[str, Any]] = []

    def add(key: str, name: str, at: datetime, text: str, items: list[tuple[str, float]] | None = None) -> None:
        steps.append({
            "key": key, "name": name, "at": at, "text": text,
            "items": [{"name": n, "qty": _g(q)} for n, q in items or [] if q > 0],
        })

    if recipe["bulk_h"] > 0:
        cold_at = shape_at - timedelta(hours=recipe["bulk_h"])
        knead_at = cold_at - timedelta(minutes=45)
    else:
        cold_at = None
        knead_at = shape_at - timedelta(hours=1)

    direct = recipe["method"] == DIRECT
    if not direct:
        biga = recipe["method"] == BIGA
        add(
            "preferment", "Préparer la biga" if biga else "Préparer le poolish",
            knead_at - timedelta(hours=recipe["pref_h"]),
            (
                f"Eau à {temps['pref']} °C. Mélanger juste assez pour mouiller la farine : de gros grumeaux, "
                f"pas une pâte lisse. Couvrir et laisser {_hours(recipe['pref_h'])}, idéalement vers 18 °C."
                if biga else
                f"Eau à {temps['pref']} °C. Mélanger sans grumeaux, couvrir et laisser "
                f"{_hours(recipe['pref_h'])} à température ambiante."
            ),
            [("Farine", qty["pref_flour"]), ("Eau", qty["pref_water"]), (yeast_name, qty["yeast"])],
        )

    first_water = qty["final_water"] - qty["held_water"]
    knead_items = []
    if not direct:
        knead_items.append(("Biga" if recipe["method"] == BIGA else "Poolish",
                            qty["pref_flour"] + qty["pref_water"] + qty["yeast"]))
    knead_items += [("Farine", qty["final_flour"]), ("Eau", first_water), ("Eau de bassinage", qty["held_water"])]
    if direct:
        knead_items.append((yeast_name, qty["yeast"]))
    knead_items += [("Sel", qty["salt"]), ("Huile", qty["oil"])]
    held = " Quand la pâte se tient, passer en vitesse 2 et verser l'eau de bassinage en filet." if (
        qty["held_water"] > 0) else " Puis vitesse 2 jusqu'à une pâte lisse."
    water = f"Eau à {temps['knead']} °C. " if temps["knead"] is not None else ""
    add(
        "petrissage", "Pétrir", knead_at,
        f"{water}Vitesse 1 pour amalgamer, sel ensuite.{held}"
        f"{' Huile à la fin.' if qty['oil'] > 0 else ''} Arrêter vers {target:g} °C à cœur, pâte lisse et décollée.",
        knead_items,
    )
    if cold_at:
        add("frigo", "Mettre la masse au frigo", cold_at,
            f"Bac légèrement huilé et fermé, {_hours(recipe['bulk_h'])} à 4 °C.")
    add("boulage", "Bouler", shape_at,
        f"{'Sortir la pâte du frigo et diviser' if cold_at else 'Diviser'} en {recipe['balls']:g} pâtons de "
        f"{recipe['ball_weight']:g} g. Bien serrer, puis apprêt couvert {_hours(recipe['proof_h'])}.")
    if recipe["preheat_min"] > 0:
        add("prechauffage", "Allumer le four", bake_at - timedelta(minutes=recipe["preheat_min"]),
            "Préchauffer la pierre et sortir les garnitures.")
    add("cuisson", "Cuire les pizzas", bake_at, "Étaler du centre vers le bord sans écraser la corniche. À table !")
    steps.sort(key=lambda step: step["at"])  # tri stable : utile si le préchauffage dépasse l'apprêt
    return steps


def total_hours(recipe: dict[str, Any]) -> float:
    """Durée entre la première étape et la cuisson."""
    hours = recipe["proof_h"] + (recipe["bulk_h"] + 0.75 if recipe["bulk_h"] > 0 else 1)
    return hours + (0 if recipe["method"] == DIRECT else recipe["pref_h"])
