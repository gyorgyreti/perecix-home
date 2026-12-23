"""The assistant (server/assist): Hungarian word forms, the sentence set in both languages on a simulated home, the
conversation (asking back, the previous device, typos) and the rights (protected, view only, a read-only token)."""

import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.assist import engine, hungarian, vocabulary  # noqa: E402
from tests.fixtures.assist_home import AUTOMATIONS, SCENES, home  # noqa: E402


class FakeHome(engine.Home):
    def __init__(self, state=None, may_control=True, failing=()):
        self._state = state or home()
        self.may_control = may_control
        self.failing = set(failing)
        self.sent = []

    def state(self):
        return self._state

    def scenes(self):
        return SCENES

    def automations(self):
        return AUTOMATIONS

    def command(self, target, device_id, command):
        self.sent.append((device_id, command))
        return (False, "controller_offline") if device_id in self.failing else (True, None)

    def run_scene(self, scene_id):
        self.sent.append(("scene", scene_id))
        return True, None

    def run_automation(self, automation_id):
        self.sent.append(("automation", automation_id))
        return True, None


def short(command):
    """A sent command in brief: (channel, {"on": False}) / (channel, "close")."""
    params = command.get("params") or {}
    if "set" in params:
        return params["channel"], params["set"]
    return params.get("channel"), params.get("action")


class Talk:
    """One conversation: say() -> the answer; `sent` holds what the last turn sent."""

    def __init__(self, test, language="hu", **home):
        self.test, self.language, self.home, self.conversation = test, language, FakeHome(**home), None

    def say(self, text=None, choice=None):
        self.home.sent.clear()
        answer = engine.answer(self.home, text or "", self.language, self.conversation, "user-1", choice)
        self.conversation = answer["conversation_id"]
        return answer

    @property
    def sent(self):
        return [(device, short(command)) if isinstance(command, dict) else (device, command)
                for device, command in self.home.sent]


class HungarianTest(unittest.TestCase):
    def test_accusative(self):
        cases = {"lámpa": "lámpát", "tévé": "tévét", "aljzat": "aljzatot", "kert": "kertet", "redőny": "redőnyt",
                 "ventilátor": "ventilátort", "mosógép": "mosógépet", "kapcsoló": "kapcsolót", "hűtő": "hűtőt",
                 "termosztát": "termosztátot", "fűtés": "fűtést", "sofőr": "sofőrt", "kávéfőző": "kávéfőzőt",
                 "ablak": "ablakot", "Shelly": "Shellyt", "Nappali lámpa": "Nappali lámpát"}
        for word, form in cases.items():
            with self.subTest(word=word):
                self.assertIn(form, hungarian.phrase_forms(word, "t"))

    def test_irregular_words(self):
        """Words the rules alone get wrong are in the exception list (ház -> házat, not házt only)."""
        self.assertIn("házat", hungarian.accusative("ház"))
        self.assertIn("falat", hungarian.accusative("fal"))
        self.assertIn("hidat", hungarian.accusative("híd"))
        self.assertIn("teraszon", hungarian.inessive("terasz"))
        self.assertIn("erkélyen", hungarian.inessive("erkély"))
        self.assertIn("pincében", hungarian.inessive("pince"))
        self.assertIn("kávéban", hungarian.inessive("kávé"))
        self.assertIn("kint", hungarian.inessive("kint"))
        self.assertEqual(hungarian.accusative("szökőkút")[0], "szökőkutat")  # a compound's last member
        self.assertIn("nyaraló teraszon", hungarian.phrase_forms("nyaraló terasz", "ban"))

    def test_places(self):
        cases = {"nappali": "nappaliban", "konyha": "konyhában", "fürdőszoba": "fürdőszobában", "kert": "kertben",
                 "garázs": "garázsban", "étkező": "étkezőben", "hálószoba": "hálószobában", "emelet": "emeleten",
                 "Nappali": "Nappaliban"}
        for word, form in cases.items():
            with self.subTest(word=word):
                self.assertIn(form, hungarian.phrase_forms(word, "ban"))
        self.assertEqual(hungarian.phrase_forms("konyha", "i"), ["konyhai"])
        self.assertEqual(hungarian.phrase_forms("kert", "i"), ["kerti"])
        self.assertEqual(hungarian.phrase_forms("nappali", "i"), ["nappali"])

    def test_abbreviations_and_numbers_take_every_likely_ending(self):
        self.assertTrue({"PC-t", "LED-et"} <= set(hungarian.accusative("PC") + hungarian.accusative("LED")))
        self.assertIn("2-t", hungarian.accusative("2"))
        self.assertIn("1-et", hungarian.accusative("1"))
        self.assertIn("3-at", hungarian.accusative("3"))
        self.assertIn("5-öt", hungarian.accusative("5"))

    def test_harmony(self):
        self.assertEqual(hungarian.harmony("nappali"), hungarian.BACK)
        self.assertEqual(hungarian.harmony("kávé"), hungarian.BACK)
        self.assertEqual(hungarian.harmony("mosógép"), hungarian.FRONT)
        self.assertEqual(hungarian.harmony("tévé"), hungarian.FRONT)
        self.assertEqual(hungarian.harmony("hűtő"), hungarian.ROUNDED)

    def test_articles(self):
        self.assertEqual(hungarian.with_article(["lámpát"]), ["lámpát", "a lámpát"])
        self.assertEqual(hungarian.with_article(["ablakot"]), ["ablakot", "az ablakot"])


# ---- the sentence set ---------------------------------------------------------------------------------------------
#
# (sentence, the intent, what is sent: [(device, (channel, value))]). A device is named as the simulated home has it
# (tests/fixtures/assist_home.py).

OFF = (1, {"on": False})
ON = (1, {"on": True})

HU = [
    ("kapcsold le a nappali lámpát", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("kapcsold ki a nappali lámpát", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("oltsd le a nappali lámpát", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("a nappali lámpát kapcsold le", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("nappali lámpa ki", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("Nappali lámpa le!", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("kapcsold be a konyhai lámpát", "TurnOn", [("d-konyha-lampa", ON)]),
    ("gyújtsd fel a konyhai lámpát", "TurnOn", [("d-konyha-lampa", ON)]),
    ("Hé Perec, kapcsold fel a konyhai lámpát kérlek", "TurnOn", [("d-konyha-lampa", ON)]),
    ("kapcsold be az állólámpát", "TurnOn", [("d-allolampa", ON)]),
    ("kapcsold be a konyhai lámpákat", "TurnOn", [("d-konyha-lampa", ON)]),
    ("kapcsold le a lámpákat a nappaliban", "TurnOff", [("d-nappali-lampa", OFF), ("d-allolampa", OFF)]),
    ("a nappaliban kapcsold le a lámpákat", "TurnOff", [("d-nappali-lampa", OFF), ("d-allolampa", OFF)]),
    ("kapcsold le mindent a nappaliban", "TurnOff",
     [("d-nappali-lampa", OFF), ("d-allolampa", OFF), ("d-hangszoro", OFF)]),
    ("a szökőkutat kapcsold be", "TurnOn", [("d-shelly", (2, {"on": True}))]),
    ("kapcsold be a kerti lámpát", "TurnOn", [("d-shelly", (1, {"on": True}))]),
    ("kapcsold be a Shelly 2PM-et", "TurnOn", [("d-shelly", (1, {"on": True})), ("d-shelly", (2, {"on": True}))]),
    ("kapcsold ki a mosógépet", "TurnOff", [("d-mosogep", OFF)]),
    ("kapcsold ki a nappali hangszórót", "TurnOff", [("d-hangszoro", OFF)]),
    ("kapcsold be a nappali klímát", "TurnOn", [("d-klima", ON)]),
    ("a nappali lámpa legyen 40 százalék", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 40}))]),
    ("állítsd a nappali lámpát 40 százalékra", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 40}))]),
    ("állítsd a nappali lámpát negyven százalékra", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 40}))]),
    ("a nappali lámpa fényerejét állítsd 70 százalékra", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 70}))]),
    ("a konyhai lámpák legyenek 40 százalékon", "SetLevel", [("d-konyha-lampa", (1, {"brightness": 40}))]),
    ("állítsd a nappali redőnyt 30 százalékra", "SetLevel", [("d-redony", (1, {"position": 30}))]),
    ("a nappali hangszóró hangerejét állítsd 20 százalékra", "SetLevel", [("d-hangszoro", (1, {"volume": 20}))]),
    ("a nappali lámpa legyen piros", "SetColor", [("d-nappali-lampa", (1, {"color": "#ff0000"}))]),
    ("állítsd a nappali lámpát kékre", "SetColor", [("d-nappali-lampa", (1, {"color": "#0000ff"}))]),
    ("legyen 22 fok a nappaliban", "SetTemperature", [("d-klima", (1, {"target_temperature": 22.0}))]),
    ("a nappaliban legyen 21,5 fok", "SetTemperature", [("d-klima", (1, {"target_temperature": 21.5}))]),
    ("állítsd a nappali klímát 23 fokra", "SetTemperature", [("d-klima", (1, {"target_temperature": 23.0}))]),
    ("a klíma fűtsön", "SetMode", [("d-klima", (1, {"mode": "heat"}))]),
    ("a nappali klíma hűtsön", "SetMode", [("d-klima", (1, {"mode": "cool"}))]),
    ("állítsd a nappali klímát szárításra", "SetMode", [("d-klima", (1, {"mode": "dry"}))]),
    ("húzd le a redőnyt", "Close", [("d-redony", (1, "close"))]),
    ("húzd fel a nappali redőnyt", "Open", [("d-redony", (1, "open"))]),
    ("nyisd ki a redőnyt", "Open", [("d-redony", (1, "open"))]),
    ("csukd be a redőnyöket a nappaliban", "Close", [("d-redony", (1, "close"))]),
    ("indítsd el a Mozi jelenetet", "RunScene", [("scene", "s1")]),
    ("Mozi jelenet", "RunScene", [("scene", "s1")]),
    ("kapcsold be az Esti fények jelenetet", "RunScene", [("scene", "s2")]),
    ("futtasd le a Reggeli ébresztés automatizmust", "RunAutomation", [("automation", "a1")]),
    ("be van kapcsolva a mosógép", "GetState", []),
    ("nyitva van a bejárati ajtó", "GetState", []),
    ("hány fok van kint", "GetTemperature", []),
    ("hány fok van a nappaliban", "GetTemperature", []),
    ("milyen párás a kertben", "GetHumidity", []),
    ("mennyit fogyaszt a mosógép", "GetPower", []),
    ("mit tudsz", "Help", []),
    ("mégse", "Cancel", []),
]

EN = [
    ("turn off the Nappali lámpa", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("switch off the Nappali lámpa", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("turn the Nappali lámpa off", "TurnOff", [("d-nappali-lampa", OFF)]),
    ("turn on the Konyhai lámpa", "TurnOn", [("d-konyha-lampa", ON)]),
    ("hey Perec, turn on the Konyhai lámpa please", "TurnOn", [("d-konyha-lampa", ON)]),
    ("turn on the lights in the Konyha", "TurnOn", [("d-konyha-lampa", ON)]),
    ("turn off all the lights in the Nappali", "TurnOff", [("d-nappali-lampa", OFF), ("d-allolampa", OFF)]),
    ("turn off everything in the Nappali", "TurnOff",
     [("d-nappali-lampa", OFF), ("d-allolampa", OFF), ("d-hangszoro", OFF)]),
    ("turn on Szökőkút", "TurnOn", [("d-shelly", (2, {"on": True}))]),
    ("set the Nappali lámpa to 40 percent", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 40}))]),
    ("set the brightness of the Nappali lámpa to 70 %", "SetLevel", [("d-nappali-lampa", (1, {"brightness": 70}))]),
    ("set the Nappali redőny to 30 percent", "SetLevel", [("d-redony", (1, {"position": 30}))]),
    ("make the Nappali lámpa red", "SetColor", [("d-nappali-lampa", (1, {"color": "#ff0000"}))]),
    ("set the temperature in the Nappali to 22 degrees", "SetTemperature", [("d-klima", (1, {"target_temperature": 22.0}))]),
    ("set the Nappali klíma to heating", "SetMode", [("d-klima", (1, {"mode": "heat"}))]),
    ("close the blinds", "Close", [("d-redony", (1, "close"))]),
    ("open the Nappali redőny", "Open", [("d-redony", (1, "open"))]),
    ("start the Mozi scene", "RunScene", [("scene", "s1")]),
    ("run the Reggeli ébresztés automation", "RunAutomation", [("automation", "a1")]),
    ("is the Mosógép on", "GetState", []),
    ("what's the temperature outside", "GetTemperature", []),
    ("what is the humidity in the Kert", "GetHumidity", []),
    ("how much power does the Mosógép use", "GetPower", []),
    ("what can you do", "Help", []),
    ("never mind", "Cancel", []),
]


def generated(language):
    """More sentences from the same pieces: each light, plug and cover by each verb, both word orders."""
    found = []
    if language == "hu":
        lights = {"d-nappali-lampa": "nappali lámpát", "d-konyha-lampa": "konyhai lámpát", "d-allolampa": "állólámpát",
                  "d-mosogep": "mosógépet", "d-hangszoro": "nappali hangszórót"}
        on = ["kapcsold be", "kapcsolj be", "kapcsold fel", "kapcsolnád be", "bekapcsolnád", "indítsd el"]
        off = ["kapcsold ki", "kapcsolj ki", "kapcsold le", "kapcsolj le", "oltsd le", "oltsd ki", "kikapcsolnád",
               "állítsd le"]
        for device, form in lights.items():
            form = hungarian.with_article([form])[1]  # "a nappali lámpát", "az állólámpát"
            for verb in on:
                found.append(("%s %s" % (verb, form), "TurnOn", [(device, ON)]))
                found.append(("%s %s" % (form, verb), "TurnOn", [(device, ON)]))
            for verb in off:
                found.append(("%s %s" % (verb, form), "TurnOff", [(device, OFF)]))
                found.append(("%s %s kérlek" % (verb, form), "TurnOff", [(device, OFF)]))
        for value in (0, 10, 25, 50, 75, 100):
            found.append(("állítsd a konyhai lámpát %d százalékra" % value, "SetLevel",
                          [("d-konyha-lampa", (1, {"brightness": max(1, value)}))]))
            found.append(("a nappali redőny legyen %d százalék" % value, "SetLevel", [("d-redony", (1, {"position": value}))]))
        for degrees in (16, 18, 20, 21, 22, 24, 26):
            found.append(("állítsd a nappali klímát %d fokra" % degrees, "SetTemperature",
                          [("d-klima", (1, {"target_temperature": float(degrees)}))]))
        for word, color in (("piros", "#ff0000"), ("zöld", "#00ff00"), ("kék", "#0000ff"), ("sárga", "#ffd000"),
                            ("lila", "#8000ff"), ("fehér", "#ffffff"), ("narancssárga", "#ff8000"), ("rózsaszín", "#ff4080")):
            found.append(("a konyhai lámpa legyen %s" % word, "SetColor", [("d-konyha-lampa", (1, {"color": color}))]))
    else:
        lights = {"d-nappali-lampa": "Nappali lámpa", "d-konyha-lampa": "Konyhai lámpa", "d-allolampa": "Állólámpa",
                  "d-mosogep": "Mosógép"}
        for device, name in lights.items():
            for verb in ("turn on", "switch on", "power on"):
                found.append(("%s the %s" % (verb, name), "TurnOn", [(device, ON)]))
                found.append(("please %s the %s" % (verb, name), "TurnOn", [(device, ON)]))
            for verb in ("turn off", "switch off", "power off", "shut off"):
                found.append(("%s the %s" % (verb, name), "TurnOff", [(device, OFF)]))
                found.append(("could you %s the %s" % (verb, name), "TurnOff", [(device, OFF)]))
        for value in (0, 10, 25, 50, 75, 100):
            found.append(("set the Konyhai lámpa to %d percent" % value, "SetLevel",
                          [("d-konyha-lampa", (1, {"brightness": max(1, value)}))]))
        for degrees in (16, 18, 20, 22, 24, 26):
            found.append(("set the Nappali klíma to %d degrees" % degrees, "SetTemperature",
                          [("d-klima", (1, {"target_temperature": float(degrees)}))]))
        for word, color in (("red", "#ff0000"), ("green", "#00ff00"), ("blue", "#0000ff"), ("purple", "#8000ff")):
            found.append(("make the Konyhai lámpa %s" % word, "SetColor", [("d-konyha-lampa", (1, {"color": color}))]))
    return found


class SentenceSetTest(unittest.TestCase):
    def setUp(self):
        engine.forget_conversations()

    def check(self, language, cases):
        for text, intent, sent in cases:
            with self.subTest(text=text):
                talk = Talk(self, language)
                answer = talk.say(text)
                self.assertEqual(answer["intent"], intent, answer["text"])
                self.assertEqual(talk.sent, sent, answer["text"])
                self.assertTrue(answer["text"])

    def test_hungarian(self):
        self.check("hu", HU + generated("hu"))

    def test_english(self):
        self.check("en", EN + generated("en"))

    def test_the_set_is_large(self):
        self.assertGreater(len(HU + generated("hu") + EN + generated("en")), 300)


class AnswersTest(unittest.TestCase):
    def setUp(self):
        engine.forget_conversations()

    def test_questions_answer_with_values(self):
        talk = Talk(self)
        self.assertEqual(talk.say("hány fok van kint")["text"], "Kerti hőmérő: 5,9 °C.")
        self.assertEqual(talk.say("hány fok van a nappaliban")["text"], "Nappali: 23,5 °C.")
        self.assertEqual(talk.say("milyen párás a kertben")["text"], "Kert: 81 %.")
        self.assertEqual(talk.say("mennyit fogyaszt a mosógép")["text"], "Mosógép: 1850,5 W.")
        self.assertEqual(talk.say("be van kapcsolva a mosógép")["text"], "Mosógép: bekapcsolva.")
        self.assertEqual(talk.say("nyitva van a bejárati ajtó")["text"], "Bejárati ajtó: nyitva.")
        self.assertEqual(talk.say("hány fok van")["text"], "A hőmérők: Nappali klíma: 23,5 °C; Kerti hőmérő: 5,9 °C.")
        english = Talk(self, "en")
        self.assertEqual(english.say("what's the temperature outside")["text"], "Kerti hőmérő: 5.9 °C.")
        self.assertEqual(talk.sent, [])

    def test_an_empty_home_and_no_thermometer(self):
        """Nothing at all, or no thermometer: said plainly (not "I did not understand")."""
        empty = Talk(self, state={"edges": []})
        for text in ("kapcsold le a lámpát", "hány fok van a nappaliban", "hány fok van kint", "mennyit fogyaszt",
                     "kapcsold ki"):
            with self.subTest(text=text):
                self.assertIn("Még nincs eszköz", empty.say(text)["text"])
        self.assertIn("There is no device", Talk(self, "en", state={"edges": []}).say("turn off the lights")["text"])
        lamps_only = Talk(self, state={"edges": [{"id": "e", "devices": [home()["edges"][0]["devices"][0]]}]})
        self.assertIn("Nincs hőmérő", lamps_only.say("hány fok van")["text"])
        no_outside = {"edges": [{"id": "e", "devices": [home()["edges"][0]["devices"][3]]}]}  # the climate only
        self.assertIn("melyik hőmérő van kint", Talk(self, state=no_outside).say("hány fok van kint")["text"])

    def test_help_tells_what_to_say(self):
        """An empty home gets the general examples; a home with devices its own (see SuggestionsTest)."""
        empty = Talk(self, state={"edges": []})
        empty.home.scenes = empty.home.automations = lambda: []
        self.assertIn("kapcsold le", empty.say("mit tudsz")["text"])
        english = Talk(self, "en", state={"edges": []})
        english.home.scenes = english.home.automations = lambda: []
        self.assertIn("turn off", english.say("what can you do")["text"])
        self.assertIn("Kapcsolok", Talk(self).say("mit tudsz")["text"])


class ConversationTest(unittest.TestCase):
    def setUp(self):
        engine.forget_conversations()

    def test_the_previous_device(self):
        talk = Talk(self)
        talk.say("kapcsold be a nappali lámpát")
        answer = talk.say("és legyen halványabb")
        self.assertEqual(answer["intent"], "Dim")
        self.assertEqual(talk.sent, [("d-nappali-lampa", (1, {"brightness": 25}))])
        talk.say("legyen világosabb")
        self.assertEqual(talk.sent, [("d-nappali-lampa", (1, {"brightness": 75}))])
        talk.say("legyen kék")
        self.assertEqual(talk.sent, [("d-nappali-lampa", (1, {"color": "#0000ff"}))])
        talk.say("kapcsold ki")
        self.assertEqual(talk.sent, [("d-nappali-lampa", OFF)])

    def test_which_one_by_button_or_by_name(self):
        talk = Talk(self)
        answer = talk.say("kapcsold be a lámpát")  # two devices named "Lámpa"
        self.assertEqual(answer["text"], "Többet is találtam. Melyikre gondolsz?")
        self.assertEqual(talk.sent, [])
        self.assertEqual([choice["label"] for choice in answer["choices"]], ["Lámpa (Nyaraló)", "Lámpa (Nyaraló terasz)"])
        answer = talk.say(choice=answer["choices"][1]["id"])
        self.assertEqual(talk.sent, [("d-nyaralo-lampa2", ON)])
        self.assertEqual(answer["text"], "Bekapcsoltam: Lámpa.")
        talk.say("kapcsold be a lámpát")
        talk.say("mégse")
        self.assertEqual(talk.sent, [])
        self.assertIsNone(engine._conversations[("user-1", talk.conversation)]["pending"])

    def test_a_domain_with_several_devices_asks(self):
        talk = Talk(self, state={"edges": [{"id": "e", "devices": home()["edges"][0]["devices"][:3]}]})
        answer = talk.say("kapcsold le a lámpát")
        self.assertEqual(len(answer["choices"]), 3)
        self.assertEqual(talk.sent, [])
        talk.say("az állólámpát")
        self.assertEqual(talk.sent, [("d-allolampa", OFF)])
        talk.say("kapcsold le az összes lámpát")
        self.assertEqual(len(talk.sent), 3)

    def test_nothing_named_and_nothing_before(self):
        talk = Talk(self)
        self.assertEqual(talk.say("kapcsold ki")["text"], "Melyik eszközre gondolsz?")
        talk.say("a konyhai lámpát")
        self.assertEqual(talk.sent, [("d-konyha-lampa", OFF)])

    def test_typos(self):
        talk = Talk(self)
        talk.say("kapcsold be a konyai lampat")  # close enough: done
        self.assertEqual(talk.sent, [("d-konyha-lampa", ON)])
        talk.say("kapcsodl ki a konyhai lámpát")  # two letters swapped
        self.assertEqual(talk.sent, [("d-konyha-lampa", OFF)])
        answer = talk.say("kapcsold ki a konyhá lámp")  # far: asked first
        self.assertTrue(answer["text"].startswith("Erre gondoltál"), answer["text"])
        self.assertEqual(talk.sent, [])
        self.assertEqual([choice["id"] for choice in answer["choices"]], ["yes", "no"])
        talk.say("igen")
        self.assertEqual(talk.sent, [("d-konyha-lampa", OFF)])
        talk.say("kapcsold ki a konyhá lámp")
        talk.say(choice="no")
        self.assertEqual(talk.sent, [])
        english = Talk(self, "en")
        english.say("trun off the Konyhai lámpa")
        self.assertEqual(english.sent, [("d-konyha-lampa", OFF)])

    def test_not_understood(self):
        talk = Talk(self)
        self.assertEqual(talk.say("mi a fővárosa Ausztráliának")["intent"], None)
        self.assertEqual(talk.sent, [])

    def test_conversations_are_the_users_own(self):
        first = Talk(self)
        first.say("kapcsold be a nappali lámpát")
        other = FakeHome()
        answer = engine.answer(other, "kapcsold ki", "hu", first.conversation, "user-2")
        self.assertEqual(other.sent, [])  # another user's conversation id is a new conversation
        self.assertEqual(answer["text"], "Melyik eszközre gondolsz?")


class RightsTest(unittest.TestCase):
    def setUp(self):
        engine.forget_conversations()

    def test_a_protected_device_is_never_switched(self):
        talk = Talk(self)
        answer = talk.say("kapcsold ki a PC aljzatot")
        self.assertEqual(talk.sent, [])
        self.assertIn("védett", answer["text"])
        self.assertEqual(answer["links"], [{"label": "PC aljzat", "controller": "edge-otthon", "device_id": "d-pc", "channel": 1}])
        everything = Talk(self)
        everything.say("kapcsold ki mindent")  # every light, plug and player: the protected one left out
        self.assertNotIn("d-pc", [device for device, _ in everything.sent])
        self.assertIn("d-mosogep", [device for device, _ in everything.sent])

    def test_view_only_is_not_switched(self):
        talk = Talk(self)
        talk.say("kapcsold ki az összes lámpát")
        self.assertNotIn("d-nyaralo-lampa", [device for device, _ in talk.sent])  # view only
        self.assertNotIn("d-offline", [device for device, _ in talk.sent])  # offline
        self.assertIn("d-nyaralo-lampa2", [device for device, _ in talk.sent])

    def test_a_read_only_token_only_asks(self):
        talk = Talk(self, may_control=False)
        answer = talk.say("kapcsold le a nappali lámpát")
        self.assertEqual(talk.sent, [])
        self.assertIn("megtekintési", answer["text"])
        self.assertEqual(talk.say("hány fok van kint")["text"], "Kerti hőmérő: 5,9 °C.")
        talk.say("indítsd el a Mozi jelenetet")
        self.assertEqual(talk.sent, [])

    def test_a_device_the_user_cannot_see_is_unknown(self):
        """The state is the user's own: a device left out of it cannot be named at all."""
        state = home()
        state["edges"][0]["devices"] = [device for device in state["edges"][0]["devices"] if device["id"] != "d-mosogep"]
        talk = Talk(self, state=state)
        talk.say("kapcsold ki a mosógépet")
        self.assertEqual(talk.sent, [])

    def test_a_failed_command_is_told(self):
        talk = Talk(self, failing={"d-konyha-lampa"})
        answer = talk.say("kapcsold be a konyhai lámpát")
        self.assertEqual(answer["results"][0]["ok"], False)
        self.assertIn("Nem sikerült", answer["text"])


class SuggestionsTest(unittest.TestCase):
    def setUp(self):
        engine.forget_conversations()

    def test_every_suggestion_is_understood(self):
        """What the assistant offers while typing it understands too (in both languages), with this home's names."""
        for code in engine.LANGUAGES:
            offered = engine.suggestions(FakeHome(), code)
            self.assertGreater(len(offered["suggestions"]), 40)
            for item in offered["suggestions"]:
                with self.subTest(language=code, text=item["text"]):
                    answer = Talk(self, code).say(item["text"])
                    self.assertIsNotNone(answer["intent"], answer["text"])
                    self.assertFalse(answer["text"].startswith(("Erre gondoltál", "Did you mean")), answer["text"])

    def test_suggestions_read_well(self):
        texts = [item["text"] for item in engine.suggestions(FakeHome(), "hu")["suggestions"]]
        self.assertIn("kapcsold be a nappali lámpát", texts)
        self.assertIn("kapcsold be a szökőkutat", texts)  # a compound's irregular last member
        self.assertIn("be van kapcsolva az állólámpa", texts)
        self.assertIn("kapcsold le a lámpákat a nappaliban", texts)
        self.assertIn("indítsd el a Mozi jelenetet", texts)
        empty = FakeHome(state={"edges": []})
        empty.scenes = empty.automations = lambda: []
        self.assertEqual(engine.suggestions(empty, "hu")["examples"], [])

    def test_help_shows_examples_from_the_home(self):
        answer = Talk(self).say("mit tudsz")
        self.assertTrue(answer["text"].endswith("Próbáld ki például:"), answer["text"])
        self.assertEqual([choice["label"] for choice in answer["choices"]],
                         ["kapcsold be a nappali lámpát", "kapcsold le a lámpákat a nappaliban",
                          "indítsd el a Mozi jelenetet", "be van kapcsolva a nappali lámpa"])
        talk = Talk(self)
        talk.say("mit tudsz")
        talk.say(choice="say:kapcsold be a nappali lámpát")  # an example pressed: said
        self.assertEqual(talk.sent, [("d-nappali-lampa", ON)])

    def test_aliases_are_names_too(self):
        state = home()
        state["edges"][0]["devices"][0]["channels"][0]["aliases"] = ["Fő lámpa", "csillár"]
        talk = Talk(self, state=state)
        talk.say("kapcsold le a csillárt")
        self.assertEqual(talk.sent, [("d-nappali-lampa", OFF)])
        talk.say("a fő lámpa legyen 30 százalék")
        self.assertEqual(talk.sent, [("d-nappali-lampa", (1, {"brightness": 30}))])
        english = Talk(self, "en", state=state)
        english.say("turn off the csillár")
        self.assertEqual(english.sent, [("d-nappali-lampa", OFF)])


class LanguagesTest(unittest.TestCase):
    def test_both_languages_have_the_same_intents_and_answers(self):
        sets = {code: yaml.safe_load((engine.SENTENCES / ("%s.yaml" % code)).read_text(encoding="utf-8"))
                for code in engine.LANGUAGES}
        self.assertEqual(set(sets["hu"]["intents"]), set(sets["en"]["intents"]))
        self.assertEqual(set(sets["hu"]["responses"]), set(sets["en"]["responses"]))
        handled = {name[3:] for name in dir(engine.Turn) if name.startswith("do_")} | {"Yes", "No"}
        self.assertEqual(set(sets["hu"]["intents"]), handled)

    def test_vocabulary_lists_both_languages(self):
        vocab = vocabulary.build(home(), SCENES, AUTOMATIONS)
        for code in engine.LANGUAGES:
            lists = vocabulary.slot_lists(vocab, code)
            self.assertTrue(lists["name"]["values"])
            self.assertTrue(lists["scene"]["values"])


class RoomTest(unittest.TestCase):
    """A sentence said to a voice satellite: with no room named, it is about the satellite's room."""

    def say(self, text, room, language="hu"):
        fake = FakeHome()
        answer = engine.answer(fake, text, language, None, "room-test", None, room)
        return [device for device, _ in fake.sent], answer

    def test_no_room_named_is_the_satellites_room(self):
        living = ["d-nappali-lampa", "d-allolampa"]
        for text, room, wanted in (
                ("kapcsold fel a lámpát", "Konyha", ["d-konyha-lampa"]),
                ("kapcsold fel a lámpát", "Nappali", living),
                ("kapcsold le az összes lámpát", "Nappali", living),
                ("kapcsolj le mindent", "Konyha", ["d-konyha-lampa"]),
                ("legyen halványabb", "Konyha", ["d-konyha-lampa"]),
                ("legyen 22 fok", "Nappali", ["d-klima"]),
                ("húzd le a redőnyt", "Nappali", ["d-redony"])):
            with self.subTest(text=text, room=room):
                self.assertEqual(self.say(text, room)[0], wanted)
        self.assertEqual(self.say("turn off the lights", "Konyha", "en")[0], ["d-konyha-lampa"])

    def test_a_named_room_or_device_wins(self):
        self.assertEqual(self.say("kapcsold be a lámpát a nappaliban", "Konyha")[0], ["d-nappali-lampa", "d-allolampa"])
        self.assertEqual(self.say("kapcsold be a mosógépet", "Konyha")[0], ["d-mosogep"])
        self.assertEqual(self.say("kapcsold be az állólámpát", "Konyha")[0], ["d-allolampa"])

    def test_nothing_fits_there(self):
        """Never another room's instead: it says there is none here."""
        for text in ("legyen 22 fok", "húzd le a redőnyt"):
            with self.subTest(text):
                sent, answer = self.say(text, "Konyha")
                self.assertEqual(sent, [])
                self.assertIn("Konyha", answer["text"])

    def test_everywhere(self):
        for text, language in (("kapcsold le mindenhol a lámpát", "hu"), ("kapcsold le a lámpát az egész házban", "hu"),
                               ("turn off the lights everywhere", "en")):
            for room in ("Konyha", None):
                with self.subTest(text=text, room=room):
                    self.assertTrue({"d-nappali-lampa", "d-allolampa", "d-konyha-lampa"} <= set(self.say(text, room, language)[0]))

    def test_the_rooms_own_temperature(self):
        self.assertIn("23,5", self.say("hány fok van", "Nappali")[1]["text"])
        self.assertNotIn("5,9", self.say("hány fok van", "Nappali")[1]["text"])

    def test_what_was_meant_before_fits_or_goes(self):
        """"Then 22 degrees" after a lamp: the climate in the room, not the lamp."""
        fake = FakeHome()
        first = engine.answer(fake, "kapcsold fel a lámpát", "hu", None, "room-test", None, "Nappali")
        engine.answer(fake, "legyen 22 fok", "hu", first["conversation_id"], "room-test", None, "Nappali")
        self.assertEqual(fake.sent[-1][0], "d-klima")

    def test_it_waits_for_an_answer(self):
        fake = FakeHome()
        answer = engine.answer(fake, "legyen halványabb", "hu", None, "room-test")
        self.assertTrue(engine.waiting("room-test", answer["conversation_id"]))
        self.assertFalse(engine.waiting("someone else", answer["conversation_id"]))


if __name__ == "__main__":
    unittest.main()
