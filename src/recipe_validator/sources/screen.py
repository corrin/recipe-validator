"""Decide which category a recipe page belongs to and how useful it is for calibration.

Two stages:
1. `categories_for_url` sorts sitemap URLs by slug, so we only fetch likely candidates.
2. `assess` reads the extracted recipe: it confirms the category from the title, rejects
   methods the simulator doesn't model yet, and scores how checkable the recipe is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# category id -> (include pattern on slug/title, exclude pattern)
RULES: dict[str, tuple[str, str]] = {
    "poultry-pieces": (
        r"chicken[- ](thigh|breast|wing|drumstick|leg|cutlet)|duck[- ]breast|turkey[- ](cutlet|breast-cutlet)",
        r"salad|soup|sandwich|wrap\b|casserole|fried|nugget|tender|stir[- ]fry|curry|stew|braise",
    ),
    "whole-birds": (
        r"roast[- ]chicken|whole[- ](roast[- ])?chicken|spatchcock|roast[- ]turkey|turkey[- ]breast|roast[- ]duck|cornish[- ]hen",
        r"salad|soup|sandwich|leftover|stock|gravy|stuffing|rotisserie[- ]chicken[- ]",
    ),
    "steaks-chops": (
        r"steak|pork[- ]chop|lamb[- ]chop|veal[- ]chop|rib[- ]?eye|sirloin|strip[- ]steak",
        r"salad|sandwich|sauce|marinade|rub\b|fried[- ]steak|tartare|stir[- ]fry|fajita|pie\b|swiss",
    ),
    "roast-joints": (
        r"prime[- ]rib|standing[- ]rib|roast[- ]beef|beef[- ]tenderloin|leg[- ]of[- ]lamb|pork[- ](loin|shoulder|roast)|porchetta|rack[- ]of[- ]lamb|ham\b",
        r"salad|sandwich|leftover|pulled|slow[- ]cooker|stuffed|bacon[- ]wrapped",
    ),
    "braises-stews": (
        r"brais|stew|short[- ]rib|pot[- ]roast|coq[- ]au[- ]vin|osso[- ]buco|pulled[- ]pork|carnitas|bourguignon",
        r"slow[- ]cooker|instant[- ]pot|pressure|crock",
    ),
    "layered-wrapped": (
        r"bacon[- ]wrapped|prosciutto[- ]wrapped|wrapped|stuffed[- ](pork|chicken|turkey|peppers?|loin)|en[- ]croute|wellington|roulade|cordon[- ]bleu",
        r"dates?\b|jalape|appetizer|salad",
    ),
    "fish-seafood": (
        r"salmon|cod\b|halibut|trout|sea[- ]bass|snapper|tuna[- ]steak|swordfish|scallop|shrimp|prawn|fish[- ]fillet",
        r"salad|soup|chowder|cake|burger|tartare|ceviche|sushi|poke|dip|smoked|cured|gravlax",
    ),
    "eggs": (
        r"(boiled|fried|scrambled|poached|baked|coddled)[- ]eggs?|omelet|frittata|quiche|eggs[- ]benedict|creme[- ]brulee|flan|custard\b",
        r"salad|sandwich|pasta|noodle|egg[- ]roll",
    ),
    "vegetables-aromatics": (
        r"roast(ed)?[- ](potato|vegetable|carrot|broccoli|cauliflower|brussels|squash|garlic)|caramelized[- ]onion|sauteed|garlic[- ](green|spinach|broccoli|mushroom)|hasselback|potatoes[- ]au|gratin",
        r"salad|soup|dip|pickle|raw",
    ),
    "rice-grains-pasta": (
        r"steamed[- ]rice|perfect[- ]rice|white[- ]rice|brown[- ]rice|basmati|pilaf|risotto|polenta|paella|jollof|baked[- ](ziti|pasta)|lasagna|mac(aroni)?[- ](and|n)[- ]cheese",
        r"salad|pudding|soup|rice[- ]cooker|instant[- ]pot|fried[- ]rice",
    ),
    "frying": (
        r"fried[- ]chicken|french[- ]fries|fries\b|tempura|schnitzel|doughnut|donut|fritter|fish[- ]and[- ]chips|chicken[- ]fried|tonkatsu|falafel|churros|beignet",
        r"air[- ]fry|oven[- ]fried|baked",
    ),
    "yeast-breads": (
        r"sandwich[- ]bread|white[- ]bread|whole[- ]wheat[- ]bread|sourdough|baguette|focaccia|brioche|challah|dinner[- ]rolls?|ciabatta|pizza[- ]dough|bagel|pullman|rye[- ]bread",
        r"bread[- ]pudding|banana|zucchini|quick|soda[- ]bread|cornbread|crouton|stuffing|bread[- ]machine",
    ),
    "cakes-quick-breads": (
        r"cake|banana[- ]bread|zucchini[- ]bread|muffin|brownie|cheesecake|pound[- ]cake|scone|cornbread|soda[- ]bread",
        r"pancake|crab[- ]cake|fish[- ]cake|cupcake[- ]frosting|no[- ]bake|cake[- ]pop|mug[- ]cake|crab|potato",
    ),
    "cookies-pastry": (
        r"cookie|shortbread|biscotti|pie[- ]crust|pie[- ]dough|puff[- ]pastry|croissant|tart\b|galette|pate[- ]brisee|choux|eclair|macaron",
        r"no[- ]bake|ice[- ]cream|cookie[- ]dough[- ](dip|bites)",
    ),
    "sugar-sauces": (
        r"caramel|toffee|fudge|brittle|butterscotch|creme[- ]anglaise|pan[- ]sauce|hollandaise|bechamel|jam\b|marmalade|reduction|dulce",
        r"cake|cookie|ice[- ]cream|popcorn|latte|apple|bars?\b|brownie|frosting|cheesecake",
    ),
}
_COMPILED = {k: (re.compile(i, re.I), re.compile(e, re.I)) for k, (i, e) in RULES.items()}

UNMODELLED = re.compile(
    r"slow[- ]cooker|crock[- ]?pot|instant[- ]pot|pressure[- ]cook|air[- ]fryer|microwave|sous[- ]vide|no[- ]bake|smoker|bread[- ]machine",
    re.I,
)
TIME = re.compile(
    r"\b\d+(?:\s*(?:-|–|to)\s*\d+)?\s*(?:sec(?:ond)?s?|min(?:ute)?s?|h(?:ou)?rs?)\b", re.I
)
TEMP = re.compile(
    r"\b\d{2,3}\s*°\s*[FC]?\b|\b\d{2,3}\s*degrees|\bgas mark \d|\b(?:low|medium(?:[- ](?:low|high))?|high)[- ]heat\b",
    re.I,
)
INTERNAL = re.compile(
    r"(internal|instant[- ]read|thermometer|registers|reads)[^.]{0,80}\d{2,3}\s*°|\d{2,3}\s*°[FC]?[^.]{0,40}(internal|thermometer)",
    re.I,
)
HEAT_STEP = re.compile(
    r"\b(bake|roast|fry|sear|saut[ée]|grill|broil|simmer|boil|brais|poach|steam|toast|cook|brown|heat)\w*",
    re.I,
)

PREHEAT = re.compile(r"\s*(pre)?heat (the )?(oven|grill|broiler)\b[^.]*\.?\s*$", re.I)


def categories_for_url(url: str) -> list[str]:
    slug = url.rsplit("/", 2)[-1] or url.rsplit("/", 2)[-2]
    return [
        cat for cat, (inc, exc) in _COMPILED.items() if inc.search(slug) and not exc.search(slug)
    ]


@dataclass
class Assessment:
    category: str | None
    score: float
    reasons: list[str]


def assess(recipe: dict, hinted: list[str]) -> Assessment:
    """Confirm the category from the title and score how checkable the recipe is."""
    title = recipe.get("title") or ""
    steps = [s["text"] for s in recipe.get("steps", [])]
    text = " ".join(steps)
    reasons: list[str] = []

    cats = [
        c for c in hinted if _COMPILED[c][0].search(title) and not _COMPILED[c][1].search(title)
    ]
    if not cats:
        return Assessment(None, 0, ["title does not match category"])
    if UNMODELLED.search(title + " " + text):
        return Assessment(None, 0, ["uses an appliance the simulator doesn't model"])
    if len(recipe.get("ingredients", [])) < 3 or len(steps) < 2:
        return Assessment(None, 0, ["too few ingredients or steps"])
    if not (TIME.search(text) and TEMP.search(text)):
        return Assessment(None, 0, ["no stated time and temperature in the method"])

    heat_steps = [s for s in steps if HEAT_STEP.search(s) and not PREHEAT.match(s)]
    timed = [s for s in heat_steps if TIME.search(s) or INTERNAL.search(s)]
    coverage = len(timed) / len(heat_steps) if heat_steps else 0.0
    score = 4.0 * coverage
    reasons.append(f"{len(timed)}/{len(heat_steps)} heat steps timed")
    if INTERNAL.search(text):
        score += 3
        reasons.append("states internal temperature")
    if re.search(r"\d{2,3}\s*°", text):
        score += 1
        reasons.append("numeric temperature")
    if re.search(
        r"\b\d+(\.\d+)?\s*(-|to)?\s*\d*\s*(inch|in\.|cm|mm)\b|\b\d+(\.\d+)?\s*(lb|pound|kg|g)\b",
        " ".join(recipe.get("ingredients", [])),
    ):
        score += 1
        reasons.append("sizes or weights given")
    if not recipe.get("cook_minutes") and not recipe.get("total_minutes"):
        score -= 0.5
    return Assessment(cats[0], round(score, 2), reasons)
