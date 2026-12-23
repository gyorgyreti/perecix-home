"""Sentences to offer: suggestions while typing and the examples in "what can you do", made from the user's own home.

Every sentence here is one the templates understand (tests/test_assist.py checks each). A Hungarian name is put in
its accusative only when the rules are sure of it (an ordinary word); an abbreviation or a number at its end gets
the form without an ending instead ("PC aljzat be"), so that no wrong Hungarian is shown.
"""

import re

from server.assist import hungarian

MAX_SUGGESTIONS = 400


def _lower_first(text):
    """"Nappali lámpa" -> "nappali lámpa" inside a sentence (an abbreviation, "PC aljzat", stays)."""
    return text[:1].lower() + text[1:] if text[:1].isupper() and not text[:2].isupper() else text


def _accusative(name):
    """"a nappali lámpát" when sure, else None."""
    last = name.split()[-1]
    if not re.fullmatch(r"[a-záéíóöőúüű]+", last.lower()) or (last.isupper() and len(last) > 1):
        return None
    return hungarian.with_article([_lower_first(hungarian.phrase_forms(name, "t")[0])])[1]


def _the(name):
    """"a nappali lámpa", "az állólámpa"."""
    return hungarian.with_article([_lower_first(name)])[1]


def _place(area):
    return hungarian.with_article([_lower_first(hungarian.phrase_forms(area, "ban")[0])])[1]


def sentences(vocabulary, language):
    """[(sentence, kind)] for this home; kind: "command" or "question"."""
    found = []

    def add(text, kind="command"):
        if text not in (item[0] for item in found):
            found.append((text, kind))

    hu = language == "hu"
    for target in vocabulary.targets:
        name = target.name
        acc = _accusative(name) if hu else None
        if target.domain in ("light", "switch", "media", "climate", "swing"):
            if hu:
                add("kapcsold be %s" % acc if acc else "%s be" % _lower_first(name))
                add("kapcsold le %s" % acc if acc else "%s ki" % _lower_first(name))
            else:
                add("turn on the %s" % name)
                add("turn off the %s" % name)
        if target.domain == "light":
            light = target.item("light")
            modes = light.options.get("color_modes") or [] if light else []
            if any(mode != "onoff" for mode in modes) or not modes:
                add("%s legyen 50 százalék" % _the(name) if hu else "set the %s to 50 percent" % name)
            if any(mode in ("rgb", "rgbw", "rgbww") for mode in modes):
                add("%s legyen kék" % _the(name) if hu else "make the %s blue" % name)
        if target.domain == "climate":
            add(("állítsd %s 22 fokra" % acc) if hu and acc else ("%s legyen 22 fok" % _the(name)) if hu else "set the %s to 22 degrees" % name)
        if target.domain == "cover":
            if hu and acc:
                add("húzd fel %s" % acc)
                add("húzd le %s" % acc)
            elif not hu:
                add("open the %s" % name)
                add("close the %s" % name)
        if target.item("power_meter") is not None:
            add(("mennyit fogyaszt %s" % _the(name)) if hu else "how much power does the %s use" % name, "question")
        if target.domain in ("light", "switch", "cover") or target.item("binary") is not None:
            add(("be van kapcsolva %s" % _the(name) if target.domain in ("light", "switch") else "nyitva van %s" % _the(name))
                if hu else "is the %s %s" % (name, "on" if target.domain in ("light", "switch") else "open"), "question")
    for area in vocabulary.areas.values():
        targets = vocabulary.in_area(area)
        domains = {target.domain for target in targets}
        if "light" in domains:
            add(("kapcsold le a lámpákat %s" % _place(area)) if hu else "turn off the lights in the %s" % area)
            add(("kapcsold fel a lámpákat %s" % _place(area)) if hu else "turn on the lights in the %s" % area)
        if domains & {"light", "switch", "media"}:
            add(("kapcsolj le mindent %s" % _place(area)) if hu else "turn off everything in the %s" % area)
        if any(target.sensors("temperature") or target.item("climate") for target in targets):
            add(("hány fok van %s" % _place(area)) if hu else "what is the temperature in the %s" % area, "question")
        if "climate" in domains:
            add(("legyen 22 fok %s" % _place(area)) if hu else "set the temperature in the %s to 22 degrees" % area)
    for scene in vocabulary.scenes:
        add(("indítsd el a %s jelenetet" % scene["name"]) if hu else "start the %s scene" % scene["name"])
    for automation in vocabulary.automations:
        add(("futtasd le a %s automatizmust" % automation["name"]) if hu else "run the %s automation" % automation["name"])
    if any(target.sensors("temperature") for target in vocabulary.targets):
        add("hány fok van kint" if hu else "what's the temperature outside", "question")
    add("mit tudsz" if hu else "what can you do", "question")
    return found[:MAX_SUGGESTIONS]


def examples(vocabulary, language, count=4):
    """A few varied sentences for "what can you do": a device, a place, a scene, a question (what the home has)."""
    found = sentences(vocabulary, language)
    places = {_place(area) for area in vocabulary.areas.values()} | {" " + area for area in vocabulary.areas.values()}
    scenes = [item["name"] for item in vocabulary.scenes + vocabulary.automations]

    def kind(text, sort):
        if sort == "question":
            return "question"
        if any(name in text for name in scenes):
            return "scene"
        if any(text.endswith(place) for place in places):
            return "place"
        return "device"

    picked = []
    for wanted in ("device", "place", "scene", "question"):
        match = next((text for text, sort in found if kind(text, sort) == wanted and text not in picked
                      and not text.startswith(("mit tudsz", "what can you do"))), None)
        if match:
            picked.append(match)
    for text, _ in found:  # a small home: fill up with what there is
        if len(picked) >= count:
            break
        if text not in picked and not text.startswith(("mit tudsz", "what can you do")):
            picked.append(text)
    return picked[:count]
