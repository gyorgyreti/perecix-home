"""The assistant's understanding: a sentence -> what it asks -> the commands, through the same path as a button.

No language model: the sentences are templates (sentences/<language>.yaml, matched with hassil), the names come from
the user's own home (vocabulary.py). What the engine adds around the matching:

- typo tolerance: words it does not know are compared with the words it does (accents left out first: "lampat" is
  "lámpát"); a close guess is used, a far one is asked back ("Did you mean …?");
- asking back: a name that fits devices on more than one device, or "the light" with several lights, gives
  buttons to choose from; the choice finishes the same request;
- the previous device: "and make it dimmer" goes to what the last command went to;
- the room: a sentence said to a voice satellite (server/satellites.py) without naming a room is about the room the
  satellite is in ("turn on the light" in the kitchen); "everywhere" makes it the whole home;
- the same rights as the web UI: only what the user sees is known at all; a command needs control access, a
  protected device is never switched (its page is offered instead), a read-only token only asks.

`Home` (the central's side) gives the state, the scenes and automations, and does the commands; tests give their own.
"""

import difflib
import re
import secrets
import threading
import time
import unicodedata
from pathlib import Path

import yaml
from hassil import Intents, recognize

from drivers._core import legacy
from drivers._core.address import Address
from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from server.assist import hungarian
from server.assist import vocabulary as vocabulary_module

LANGUAGES = ("hu", "en")
SENTENCES = Path(__file__).resolve().parent / "sentences"
MAX_TEXT = 300
CONVERSATION_SECONDS = 15 * 60
MAX_CONVERSATIONS = 500
MAX_CHOICES = 8
MAX_LISTED = 6
SURE = 0.85  # a corrected word at least this close is used without asking
OUTSIDE = {"kint", "kinn", "kert", "terasz", "udvar", "erkély", "kültér", "outside", "outdoors", "garden", "patio",
           "yard", "balcony"}
# "Everywhere" in a sentence said in a room: the whole home, not only that room.
EVERYWHERE = re.compile(r"\b(?:mindenhol|mindenütt|az egész (?:házban|lakásban|otthonban)|everywhere|in the whole (?:house|home|flat)|"
                        r"in every room)\b", re.I)
LIGHT_INTENTS = ("SetLevel", "SetColor", "Dim", "Brighten")  # with nothing named, in a room: its lights
# The codes of a command held back by a rule of its sender (an AI's levels, a voice satellite's): said in words.
HELD = ("ai_pending", "ai_denied", "ai_stopped", "ai_rate_limited", "ai_too_many_pending", "voice_denied")
ON_OFF = ("light", "switch", "media", "climate", "swing")
STEP = {"light": 25, "media": 10}


class Home:
    """The central's side, as the engine uses it (the central and the tests give one)."""

    may_control = True

    def state(self):
        raise NotImplementedError

    def scenes(self):
        return []

    def automations(self):
        return []

    def command(self, target, device_id, command):
        """Sends one of today's device commands; -> (ok, error code or None)."""
        raise NotImplementedError

    def run_scene(self, scene_id):
        raise NotImplementedError

    def run_automation(self, automation_id):
        raise NotImplementedError


# ---- the sentences ------------------------------------------------------------------------------------------------

_languages = {}
_languages_lock = threading.Lock()


def _strip(word):
    return "".join(char for char in unicodedata.normalize("NFD", word) if unicodedata.category(char) != "Mn")


WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)?", re.UNICODE)


class Language:
    def __init__(self, language):
        data = yaml.safe_load((SENTENCES / ("%s.yaml" % language)).read_text(encoding="utf-8"))
        self.code = language
        for name in ("domain_t", "domain"):  # "a lámpákat", "the lights": the article with each domain word
            values = data["lists"][name]["values"]
            articles = ("a ", "az ") if language == "hu" else ("the ",)
            values += [{"in": article + value["in"], "out": value["out"]} for value in list(values) for article in articles
                       if language != "hu" or (article == "az ") == (value["in"][:1] in "aáeéiíoóöőuúüű")]
        # What a kind of device is called ("lámpa", "lamp" -> light): a device may have the same word as its name.
        self.kinds = {value["in"].casefold(): value["out"] for name in ("domain", "domain_t") for value in data["lists"][name]["values"]}
        self.responses = data.pop("responses")
        self.skip_words = list(data.get("skip_words") or [])
        self.intents = Intents.from_dict(data)
        words = set()
        texts = list(data.get("expansion_rules", {}).values()) + self.skip_words
        for intent in data["intents"].values():
            for block in intent["data"]:
                texts += block["sentences"]
        for item in data.get("lists", {}).values():
            texts += [value["in"] for value in item.get("values", [])]
        for text in texts:
            words.update(word.lower() for word in WORD.findall(re.sub(r"\{\w+\}|<\w+>", " ", text)))
        self.words = words

    def say(self, key, **values):
        return self.responses[key].format(**values)


def language(code):
    with _languages_lock:
        if code not in _languages:
            _languages[code] = Language(code)
        return _languages[code]


# ---- conversations ------------------------------------------------------------------------------------------------

_conversations = {}
_conversations_lock = threading.Lock()


def _conversation(user_key, conversation_id):
    """The conversation's memory (the last targets, what waits for an answer); a new one for an unknown id."""
    now = time.time()
    with _conversations_lock:
        for key in [key for key, item in _conversations.items() if now - item["at"] > CONVERSATION_SECONDS]:
            _conversations.pop(key)
        if not (isinstance(conversation_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{8,64}", conversation_id)):
            conversation_id = secrets.token_urlsafe(12)
        key = (user_key, conversation_id)
        if key not in _conversations and len(_conversations) >= MAX_CONVERSATIONS:
            _conversations.pop(min(_conversations, key=lambda item: _conversations[item]["at"]))
        item = _conversations.setdefault(key, {"id": conversation_id, "last": [], "pending": None, "at": now})
        item["at"] = now
        return item


def forget_conversations(user_key=None):
    """A user's conversations forgotten (they deleted them), or everyone's (tests: a clean start)."""
    with _conversations_lock:
        for key in [key for key in _conversations if user_key is None or key[0] == user_key]:
            _conversations.pop(key)


def waiting(user_key, conversation_id):
    """Whether the conversation waits for an answer (it asked "which one?"): a voice satellite then listens on."""
    with _conversations_lock:
        item = _conversations.get((user_key, conversation_id))
        return bool(item and item["pending"])


# ---- understanding ------------------------------------------------------------------------------------------------

def _known_words(lang, lists):
    words = set(lang.words)
    for item in lists.values():
        for value in item["values"]:
            words.update(word.lower() for word in WORD.findall(value["in"]))
    return words


def _closeness(typed, known):
    """How close a typed word is to a known one (0..1); two swapped neighbouring letters count as nearly equal."""
    if len(typed) == len(known) and sorted(typed) == sorted(known):
        swapped = [index for index in range(len(typed)) if typed[index] != known[index]]
        if len(swapped) == 2 and swapped[1] == swapped[0] + 1:
            return 0.95
    return difflib.SequenceMatcher(None, typed, known).ratio()


def corrections(text, words, limit=8):
    """The text with its unknown words replaced by close known ones: [(text, the lowest closeness of a replaced
    word)], the likeliest first (a word may have several close ones: each is tried)."""
    stripped = {}
    for word in words:
        stripped.setdefault(_strip(word), word)
    options = []
    for match in WORD.finditer(text):
        token = match.group(0)
        lower = token.lower()
        if lower in words:
            continue
        bare = _strip(lower)
        guesses = difflib.get_close_matches(bare, list(stripped), n=6, cutoff=0.7)
        scored = sorted(((stripped[guess], 1.0 if guess == bare else _closeness(bare, guess)) for guess in guesses),
                        key=lambda item: -item[1])  # typed without accents: the same word, 1.0
        scored = [item for item in scored if item[1] >= 0.75][:3]
        if scored:
            options.append((match.span(), scored))
    if not options:
        return []
    results = [(text, 1.0)]
    for (start, end), choices in reversed(options):  # from the end: the spans before stay valid
        results = [(current[:start] + word + current[end:], min(closeness, score))
                   for current, closeness in results for word, score in choices][:limit * 3]
    return sorted(results, key=lambda item: -item[1])[:limit]


def _recognize(lang, text, slot_lists):
    return recognize(text, lang.intents, slot_lists=slot_lists, skip_words=lang.skip_words, language=lang.code)


def _entities(result):
    return {name: entity.value for name, entity in result.entities.items()}


# ---- the answer ---------------------------------------------------------------------------------------------------

def suggestions(home, language_code="hu"):
    """The sentences to offer while typing (this home's own), and a few examples."""
    from server.assist.examples import examples, sentences
    lang = language(language_code if language_code in LANGUAGES else "hu")
    vocabulary = vocabulary_module.build(home.state(), home.scenes(), home.automations())
    return {"suggestions": [{"text": text, "kind": kind} for text, kind in sentences(vocabulary, lang.code)],
            "examples": examples(vocabulary, lang.code)}


def answer(home, text, language_code="hu", conversation_id=None, user_key="", choice=None, room=None):
    """One turn: the user's text (or a pressed choice) -> {"conversation_id", "text", "intent", "targets",
    "results", "choices", "links"}. `room`: where it was said (a voice satellite's room), or None."""
    lang = language(language_code if language_code in LANGUAGES else "hu")
    conversation = _conversation(user_key, conversation_id)
    text = (text or "").strip()[:MAX_TEXT]
    everywhere = bool(EVERYWHERE.search(text))
    if everywhere:
        text = " ".join(EVERYWHERE.sub(" ", text).split())
    turn = Turn(home, lang, conversation, room, everywhere)
    return turn.run(text, choice)


class Turn:
    def __init__(self, home, lang, conversation, room=None, everywhere=False):
        self.home, self.lang, self.conversation = home, lang, conversation
        self.room, self.everywhere = None if everywhere else room, everywhere
        self.vocabulary = vocabulary_module.build(home.state(), home.scenes(), home.automations())
        self.lists = vocabulary_module.slot_lists(self.vocabulary, lang.code)
        self.slot_lists = Intents.from_dict({"language": lang.code, "intents": {}, "lists": self.lists}).slot_lists
        self.by_key = {target.key: target for target in self.vocabulary.targets}

    def reply(self, text, intent=None, targets=(), results=(), choices=(), links=(), understood=True):
        """`understood`: False when the sentence was not recognized at all (the chat may hand it to the user's AI)."""
        return {"conversation_id": self.conversation["id"], "text": text, "intent": intent, "understood": understood,
                "targets": [{"controller": target.edge, "device_id": target.device_id, "channel": target.channel,
                             "name": target.name} for target in targets],
                "results": list(results), "choices": list(choices), "links": list(links)}

    def run(self, text, choice):
        pending = self.conversation["pending"]
        if isinstance(choice, str) and choice.startswith("say:"):  # an offered sentence, pressed: said as it is
            text, choice = choice[4:], None
        elif choice is not None and pending:
            return self.chosen(pending, choice)
        if not text:
            return self.reply(self.lang.say("not_understood"), understood=False)
        result = _recognize(self.lang, text, self.slot_lists)
        if result is None:
            for corrected, closeness in corrections(text, _known_words(self.lang, self.lists)):
                result = _recognize(self.lang, corrected, self.slot_lists)
                if result is None:
                    continue
                if closeness < SURE:
                    self.conversation["pending"] = {"type": "confirm", "text": corrected}
                    return self.reply(self.lang.say("did_you_mean", text=corrected), choices=self.yes_no())
                break
        if result is None:
            self.conversation["pending"] = None
            if not self.vocabulary.targets:
                return self.reply(self.lang.say("no_devices"), understood=False)
            return self.reply(self.lang.say("not_understood"), understood=False)
        intent, slots = result.intent.name, _entities(result)
        if pending:
            followed = self.follow_up(pending, intent, slots)
            if followed is not None:
                return followed
        self.conversation["pending"] = None
        return self.intent(intent, slots)

    # -- asking back ---------------------------------------------------------------------------------------------

    def yes_no(self):
        return [{"id": "yes", "label": self.lang.say("yes")}, {"id": "no", "label": self.lang.say("no")}]

    def chosen(self, pending, choice):
        if pending["type"] == "confirm":
            self.conversation["pending"] = None
            if choice == "yes":
                return self.run(pending["text"], None)
            return self.reply(self.lang.say("cancelled"))
        if pending["type"] == "which":
            self.conversation["pending"] = None
            if choice not in pending["options"] or choice not in self.by_key:
                return self.reply(self.lang.say("cancelled"))
            return self.intent(pending["intent"], pending["slots"], [self.by_key[choice]])
        self.conversation["pending"] = None
        return self.reply(self.lang.say("nothing_pending"))

    def follow_up(self, pending, intent, slots):
        """An answer to what was asked: yes/no to a guess, a name to "which one", or "cancel"."""
        if intent == "Cancel":
            self.conversation["pending"] = None
            return self.reply(self.lang.say("cancelled"))
        if pending["type"] == "confirm" and intent in ("Yes", "No"):
            return self.chosen(pending, "yes" if intent == "Yes" else "no")
        if pending["type"] in ("which", "target") and intent == "GetState" and ("name" in slots or "name_t" in slots):
            named = self.named(slots)
            if pending["type"] == "which":
                named = [target for target in named if target.key in pending["options"]] or named
            self.conversation["pending"] = None
            return self.intent(pending["intent"], pending["slots"], named)
        return None

    def ask_which(self, intent, slots, candidates):
        options = candidates[:MAX_CHOICES]
        self.conversation["pending"] = {"type": "which", "intent": intent, "slots": slots,
                                        "options": [target.key for target in options]}
        return self.reply(self.lang.say("which"), intent=intent,
                          choices=[{"id": target.key, "label": self.label(target)} for target in options])

    def label(self, target):
        """A choice's text: its name, and where it is when that tells it apart."""
        extra = [tag for tag in target.areas[:1]]
        if target.name != target.device_name:
            extra.insert(0, target.device_name)
        return target.name + (" (%s)" % ", ".join(extra) if extra else "")

    # -- the targets ---------------------------------------------------------------------------------------------

    def named(self, slots):
        key = slots.get("name") or slots.get("name_t")
        return list(self.vocabulary.names.get(key, [])) if key else []

    def here(self, targets):
        """Those of the targets that are in the room it was said in; all of them where none is (or no room)."""
        inside = {target.key for target in self.vocabulary.in_area(self.room)} if self.room else set()
        return [target for target in targets if target.key in inside] or targets

    def kind_named(self, slots, named):
        """The kind of device meant where a device elsewhere is called just that: "the lamp" said in a room is the
        room's lamp, not the holiday home's device named "Lamp". None: the name stands for itself."""
        key = slots.get("name") or slots.get("name_t")
        if not named or not (self.room or self.everywhere):
            return None
        if self.room and any(target in self.vocabulary.in_area(self.room) for target in named):
            return None
        forms = [key] + (hungarian.phrase_forms(key, "t") if self.lang.code == "hu" else [])
        return next((self.lang.kinds[form.casefold()] for form in forms if form.casefold() in self.lang.kinds), None)

    def last(self):
        return [self.by_key[key] for key in self.conversation["last"] if key in self.by_key]

    def resolve(self, intent, slots, fits, everything=False):
        """(the targets, or None and a reply asking back). `fits(target)`: whether the intent applies to it."""
        if not self.vocabulary.targets:
            return None, self.reply(self.lang.say("no_devices"), intent=intent)
        named = self.named(slots)
        kind = self.kind_named(slots, named)
        if kind:
            named, slots = [], {**slots, "domain": kind}
        if named:
            fitting = self.here([target for target in named if fits(target)] or named)
            devices = {(target.edge, target.device_id) for target in fitting}
            if len(devices) > 1:
                return None, self.ask_which(intent, slots, fitting)
            return fitting, None
        area = slots.get("area_ban") or slots.get("area") or slots.get("area_i")
        domain = slots.get("domain_t") or slots.get("domain")
        if self.everywhere:
            slots = {**slots, "all": True}
        if not area and (domain or everything):
            area = self.room  # said in a room, no other named: that room
        if area or domain or everything:
            pool = self.vocabulary.in_area(self.vocabulary.areas.get(area, area)) if area else self.vocabulary.targets
            if domain:
                pool = [target for target in pool if target.domain == domain]
            elif everything:
                pool = [target for target in pool if target.domain in ("light", "switch", "media")]
            pool = [target for target in pool if fits(target)]
            if not pool:
                kind = self.lang.say("domain_" + domain) if domain else self.lang.say("domain_all")
                if area:
                    return None, self.reply(self.lang.say("not_found_area", domain=kind, area=self.vocabulary.areas.get(area, area)), intent=intent)
                return None, self.reply(self.lang.say("not_found_domain", domain=kind), intent=intent)
            # "the light" (no "all", no place) with lights on several devices: which one.
            if domain and not area and not slots.get("all") and len({(t.edge, t.device_id) for t in pool}) > 1:
                return None, self.ask_which(intent, slots, pool)
            return pool, None
        last = [target for target in self.last() if fits(target)]
        if last:
            return last, None
        if self.room and intent in LIGHT_INTENTS:
            pool = [target for target in self.vocabulary.in_area(self.room) if target.domain == "light" and fits(target)]
            if pool:
                return pool, None
        if not self.vocabulary.targets:
            return None, self.reply(self.lang.say("no_devices"), intent=intent)
        self.conversation["pending"] = {"type": "target", "intent": intent, "slots": slots}
        return None, self.reply(self.lang.say("no_target"), intent=intent)

    # -- doing it ------------------------------------------------------------------------------------------------

    def intent(self, intent, slots, targets=None):
        handler = getattr(self, "do_" + intent, None)
        if handler is None:  # Yes / No with nothing asked
            return self.reply(self.lang.say("nothing_pending"), intent=intent)
        return handler(slots, targets)

    def names(self, targets):
        names = list(dict.fromkeys(target.name for target in targets))
        if len(names) == 1:
            return names[0]
        return "%s %s %s" % (", ".join(names[:-1]), self.lang.say("and"), names[-1])

    def act(self, intent, slots, targets, fits, build, done, value=None, everything=False):
        """The common path of a command: targets -> rights -> one command each -> the answer."""
        if targets is None:
            targets, asked = self.resolve(intent, slots, fits, everything)
            if targets is None:
                return asked
        targets = [target for target in targets if fits(target)] or targets
        allowed, refused, results, links = [], {"protected": [], "view_only": [], "offline": [], "unsupported": []}, [], []
        for target in targets:
            if target.protected:
                refused["protected"].append(target)
                links.append(self.link(target))
            elif target.access != "control" or not self.home.may_control:
                refused["view_only"].append(target)
            elif not target.online:
                refused["offline"].append(target)
            elif not fits(target):
                refused["unsupported"].append(target)
            else:
                allowed.append(target)
        done_targets, failed = [], []
        for target in allowed:
            try:
                command = build(target)
            except DriverError:
                refused["unsupported"].append(target)
                continue
            if command is None:
                refused["unsupported"].append(target)
                continue
            ok, code = self.home.command(target.edge, target.device_id, command)
            results.append({"controller": target.edge, "device_id": target.device_id, "channel": target.channel,
                            "name": target.name, "ok": ok, **({"error": code} if not ok else {})})
            (done_targets if ok else failed).append((target, code))
        texts = []
        if done_targets:
            texts.append(self.lang.say(done, names=self.names([target for target, _ in done_targets]),
                                       value=self.number(value) if isinstance(value, (int, float)) else value))
            self.conversation["last"] = [target.key for target, _ in done_targets]
        for code in HELD:
            held = [target for target, failure in failed if failure == code]
            if held:  # an AI's or a voice satellite's command: the central's rules said so
                texts.append(self.lang.say(code, names=self.names(held)))
        failed = [(target, code) for target, code in failed if code not in HELD]
        if failed:
            texts.append(self.lang.say("failed", names=self.names([target for target, _ in failed]),
                                       reason=", ".join(sorted({code or "error" for _, code in failed}))))
        for kind, items in refused.items():
            if items:
                texts.append(self.lang.say(kind, names=self.names(items)))
        if not texts:
            texts.append(self.lang.say("not_understood"))
        return self.reply(" ".join(texts), intent=intent, targets=targets, results=results, links=links)

    def link(self, target):
        return {"label": target.name, "controller": target.edge, "device_id": target.device_id, "channel": target.channel}

    def number(self, value):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        text = str(round(value, 1)) if isinstance(value, float) else str(value)
        return text.replace(".", ",") if self.lang.code == "hu" else text

    @staticmethod
    def command(target, kind, set_values=None, action=None, args=None):
        item = target.item(kind)
        if item is None:
            return None
        return legacy.to_command(target.device, Address(target.device_id, target.channel, item.type, item.instance),
                                 set_values, action, args)

    # TurnOn / TurnOff

    def _switch(self, slots, targets, on):
        def fits(target):
            return target.domain in ON_OFF + ("cover", "vacuum") and target.domain != "sensor"

        def build(target):
            if target.domain == "cover":
                return self.command(target, "cover", action="open" if on else "close", args={})
            if target.domain == "vacuum":
                return self.command(target, "vacuum", action="start" if on else "return_home", args={})
            kind = next((item.type for item in target.items if item.type in ON_OFF), None)
            return self.command(target, kind, {"on": on}) if kind else None

        everything = bool(slots.get("everything"))
        return self.act("TurnOn" if on else "TurnOff", slots, targets, fits, build, "done_on" if on else "done_off",
                        everything=everything)

    def do_TurnOn(self, slots, targets):
        return self._switch(slots, targets, True)

    def do_TurnOff(self, slots, targets):
        return self._switch(slots, targets, False)

    # Levels, colour, temperature, mode

    def do_SetLevel(self, slots, targets):
        level = int(slots["level"])

        def fits(target):
            return target.domain in ("light", "cover", "media")

        def build(target):
            if target.domain == "light":
                return self.command(target, "light", {"brightness": max(1, level)})
            if target.domain == "cover":
                return self.command(target, "cover", {"position": level})
            return self.command(target, "media", {"volume": level})

        return self.act("SetLevel", slots, targets, fits, build, "done_level", level)

    def _step(self, slots, targets, up):
        def fits(target):
            return target.domain in ("light", "media")

        def build(target):
            if target.domain == "light":
                state = target.item("light").state
                now = state.get("brightness") if state.get("on") else 0
                now = 100 if now is None and state.get("on") else now or 0
                return self.command(target, "light", {"brightness": max(1, min(100, now + (STEP["light"] if up else -STEP["light"])))})
            now = target.item("media").state.get("volume") or 0
            return self.command(target, "media", {"volume": max(0, min(100, now + (STEP["media"] if up else -STEP["media"])))})

        return self.act("Brighten" if up else "Dim", slots, targets, fits, build, "done_brighten" if up else "done_dim")

    def do_Dim(self, slots, targets):
        return self._step(slots, targets, False)

    def do_Brighten(self, slots, targets):
        return self._step(slots, targets, True)

    def do_SetColor(self, slots, targets):
        color = slots.get("color") or slots.get("color_ra")

        def fits(target):
            light = target.item("light")
            return bool(light) and any(mode in ("rgb", "rgbw", "rgbww") for mode in light.options.get("color_modes") or [])

        return self.act("SetColor", slots, targets, fits, lambda target: self.command(target, "light", {"color": color}),
                        "done_color")

    def do_SetTemperature(self, slots, targets):
        degrees = float(slots["temperature"])

        def fits(target):
            return target.domain == "climate"

        if not (targets or self.named(slots) or any(fits(target) for target in self.last())):
            slots = {**slots, "domain": "climate"}  # "22 degrees in the living room": its climate devices
        return self.act("SetTemperature", slots, targets, fits,
                        lambda target: self.command(target, "climate", {"target_temperature": degrees}),
                        "done_temperature", degrees)

    def do_SetMode(self, slots, targets):
        mode = slots.get("mode_ra") or slots.get("mode_verb")

        def fits(target):
            climate = target.item("climate")
            return bool(climate) and mode in (climate.options.get("modes") or [mode])

        if not (targets or self.named(slots) or any(fits(target) for target in self.last())):
            slots = {**slots, "domain": "climate"}
        return self.act("SetMode", slots, targets, fits,
                        lambda target: self.command(target, "climate", {"mode": mode}), "done_mode",
                        self.lang.say("mode_" + mode))

    def _cover(self, slots, targets, opening):
        def fits(target):
            return target.domain == "cover"

        if not (targets or self.named(slots) or slots.get("area_ban") or slots.get("domain_t")
                or any(fits(target) for target in self.last())):
            slots = {**slots, "domain_t": "cover"}
        return self.act("Open" if opening else "Close", slots, targets, fits,
                        lambda target: self.command(target, "cover", action="open" if opening else "close", args={}),
                        "done_open" if opening else "done_close")

    def do_Open(self, slots, targets):
        return self._cover(slots, targets, True)

    def do_Close(self, slots, targets):
        return self._cover(slots, targets, False)

    # Scenes and automations

    def _run(self, kind, slots):
        key = slots.get(kind) or slots.get(kind + "_t")
        items = self.vocabulary.scenes if kind == "scene" else self.vocabulary.automations
        item = next((item for item in items if vocabulary_module._norm(item["name"]) == key), None)
        if item is None:
            return self.reply(self.lang.say("not_understood"))
        if not self.home.may_control:
            return self.reply(self.lang.say("view_only", names=item["name"]))
        ok, code = (self.home.run_scene if kind == "scene" else self.home.run_automation)(item["id"])
        if not ok and code in HELD:
            return self.reply(self.lang.say(code, names=item["name"]), intent="Run" + kind.title(),
                              results=[{"name": item["name"], "ok": False, "error": code}])
        if not ok:
            return self.reply(self.lang.say("failed", names=item["name"], reason=code or "error"),
                              intent="Run" + kind.title(), results=[{"name": item["name"], "ok": False, "error": code}])
        return self.reply(self.lang.say("done_" + kind, name=item["name"]), intent="Run" + kind.title(),
                          results=[{"name": item["name"], "ok": True}])

    def do_RunScene(self, slots, targets):
        return self._run("scene", slots)

    def do_RunAutomation(self, slots, targets):
        return self._run("automation", slots)

    # Questions

    def do_GetState(self, slots, targets):
        if targets is None:
            targets = self.here(self.named(slots)) or self.last()
        if not targets:
            return self.reply(self.lang.say("no_target"), intent="GetState")
        self.conversation["last"] = [target.key for target in targets]
        return self.reply(" ".join(self.state_of(target) for target in targets[:MAX_LISTED]), intent="GetState",
                          targets=targets, links=[self.link(target) for target in targets[:MAX_LISTED]])

    def state_of(self, target):
        say, name = self.lang.say, target.name
        cover = target.item("cover")
        if cover is not None:
            position = cover.state.get("position")
            if position is not None:
                return say("state_position", name=name, value=self.number(position))
            state = cover.state.get("state")
            return say("state_open" if state in ("open", "opening") else "state_closed" if state else "state_unknown", name=name)
        media = target.item("media")
        if media is not None and media.state.get("on") and media.state.get("playback"):
            playing = media.state["playback"]
            return say("state_media", name=name, playing=say(playing if playing in ("playing", "paused") else "idle"))
        for item in target.items:
            if item.type in ON_OFF:
                on = item.state.get("on")
                return say("state_unknown" if on is None else "state_on" if on else "state_off", name=name)
        binary = target.item("binary")
        if binary is not None:
            value = binary.state.get("value")
            if value is None:
                return say("state_unknown", name=name)
            if binary.device_class in ("door", "window", "opening", "garage_door"):
                return say("state_open" if value else "state_closed", name=name)
            return say("state_on" if value else "state_off", name=name)
        values = [self.reading(item) for item in target.items if item.type.startswith("sensor:")]
        values = [value for value in values if value]
        if values:
            return say("state_value", name=name, value=", ".join(values[:3]))
        return say("state_unknown", name=name)

    def reading(self, item):
        value = item.state.get("value")
        if value is None or isinstance(value, bool):
            return None
        unit = (default_catalog().capabilities["sensor"]["classes"].get(item.type.split(":", 1)[1]) or {}).get("unit", "")
        return ("%s %s" % (self.number(value), unit)).strip() if isinstance(value, (int, float)) else str(value)

    def _measure(self, intent, slots, targets, sensor, single, several, missing):
        """A temperature or humidity question: a place, a named device, outside, or every one there is."""
        area = slots.get("area_ban") or slots.get("area") or slots.get("area_i")
        if not self.vocabulary.targets:
            return self.reply(self.lang.say("no_devices"), intent=intent)
        if targets is None:
            if slots.get("outside"):
                pool = [target for target in self.vocabulary.targets
                        if any(vocabulary_module._norm(tag) in OUTSIDE for tag in target.areas)
                        or any(word in target.name.lower() for word in ("kül", "kint", "outdoor", "outside"))]
                if not pool:
                    found = self.readings(self.vocabulary.targets, sensor)
                    key = "no_outside" if found else missing
                    return self.reply(self.lang.say(key, where=self.lang.say("outside_where")), intent=intent)
            elif area:
                pool = self.vocabulary.in_area(self.vocabulary.areas.get(area, area))
            else:
                pool = self.here(self.named(slots))
                if not pool and self.room and self.readings(self.vocabulary.in_area(self.room), sensor):
                    area, pool = self.room, self.vocabulary.in_area(self.room)
                pool = pool or self.vocabulary.targets
        else:
            pool = targets
        found = self.readings(pool, sensor)
        if not found:
            where = self.lang.say("outside_where") if slots.get("outside") else \
                self.lang.say("in_where", area=self.vocabulary.areas.get(area, area)) if area else ""
            return self.reply(self.lang.say(missing, where=where), intent=intent)
        if area and len(found) > 1:
            average = sum(value for _, value in found) / len(found)
            return self.reply(self.lang.say(single, place=self.vocabulary.areas.get(area, area), value=self.number(round(average, 1))),
                              intent=intent)
        if len(found) == 1:
            target, value = found[0]
            place = self.vocabulary.areas.get(area, area) if area else target.name
            return self.reply(self.lang.say(single, place=place, value=self.number(value)), intent=intent, targets=[target])
        unit = "°C" if sensor == "temperature" else "%"
        listed = "; ".join("%s: %s %s" % (target.name, self.number(value), unit) for target, value in found[:MAX_LISTED])
        return self.reply(self.lang.say(several, values=listed), intent=intent, targets=[target for target, _ in found[:MAX_LISTED]])

    @staticmethod
    def readings(targets, sensor):
        found = []
        for target in targets:
            for item in target.sensors(sensor):
                if isinstance(item.state.get("value"), (int, float)) and not isinstance(item.state.get("value"), bool):
                    found.append((target, item.state["value"]))
            if sensor == "temperature" and target.item("climate") is not None:
                current = target.item("climate").state.get("current_temperature")
                if isinstance(current, (int, float)):
                    found.append((target, current))
        return found

    def do_GetTemperature(self, slots, targets):
        return self._measure("GetTemperature", slots, targets, "temperature", "temperature", "temperatures", "no_thermometer")

    def do_GetHumidity(self, slots, targets):
        return self._measure("GetHumidity", slots, targets, "humidity", "humidity", "humidities", "no_hygrometer")

    def do_GetPower(self, slots, targets):
        if not self.vocabulary.targets:
            return self.reply(self.lang.say("no_devices"), intent="GetPower")
        pool = targets or self.named(slots) or self.vocabulary.targets
        found = []
        for target in pool:
            meter = target.item("power_meter")
            if meter is not None and isinstance(meter.state.get("power"), (int, float)):
                found.append((target, meter.state["power"]))
        if not found:
            return self.reply(self.lang.say("no_meter", where=""), intent="GetPower")
        if len(found) == 1:
            target, value = found[0]
            return self.reply(self.lang.say("power", name=target.name, value=self.number(value)), intent="GetPower", targets=[target])
        listed = "; ".join("%s: %s W" % (target.name, self.number(value)) for target, value in found[:MAX_LISTED])
        return self.reply(self.lang.say("powers", values=listed), intent="GetPower")

    def do_Help(self, slots, targets):
        from server.assist.examples import examples
        own = examples(self.vocabulary, self.lang.code)
        # With the home's own examples (as buttons) a short summary; without them the general examples.
        text = self.lang.say("help_short") + " " + self.lang.say("help_examples") if own else self.lang.say("help")
        return self.reply(text, intent="Help", choices=[{"id": "say:" + item, "label": item} for item in own])

    def do_Cancel(self, slots, targets):
        return self.reply(self.lang.say("cancelled"), intent="Cancel")
