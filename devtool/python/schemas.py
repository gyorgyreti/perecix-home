"""JSON Schemas of a driver folder's description files, for code completion in the editor (VSCode reads them through
.vscode/settings.json): manifest.json, models.json, strings.hu.json.

They are made from the sources the controllers check with (drivers/_core/catalog.json and schema.py's lists), and
the names of the features from the app's own texts, so they cannot drift: tests/test_devtool.py fails when the
committed files differ from what this makes. After changing the catalogue or schema.py:

    python devtool/python/schemas.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from drivers._core import schema  # noqa: E402
from drivers._core.catalog import ENUM_VALUE, default_catalog  # noqa: E402
from drivers._core.errors import ERROR_CODES  # noqa: E402
from drivers._core.model import CATEGORIES  # noqa: E402

OUT = ROOT / "devtool" / "schemas"
MESSAGES = ROOT / "shared" / "ui" / "src" / "capabilities" / "messages.ts"
ID = ENUM_VALUE.pattern

TRANSPORT_TEXT = {"lan": "Helyi hálózat, kábel", "wifi": "Wi-Fi a helyi hálózaton", "ble": "Bluetooth LE",
                  "zigbee": "Zigbee, koordinátoron át", "thread": "Thread / Matter", "zwave": "Z-Wave, vezérlőn át",
                  "cloud": "A gyártó felhője", "bridge": "A gyártó hídja vagy gatewaye",
                  "serial": "Soros port (USB-kábel a vezérlőn, vagy hálózati átalakító)"}
IOT_TEXT = {"local_push": "Helyi, az eszköz maga jelzi a változást", "local_polling": "Helyi, a vezérlő kérdezi le",
            "cloud_push": "Felhő, a felhő jelzi a változást", "cloud_polling": "Felhő, a vezérlő kérdezi le",
            "assumed": "Az eszköz nem jelez vissza: az állapot feltételezett"}
PAIRING_TEXT = {"confirm_device": "A felhasználó jóváhagyja a talált eszközt", "code": "Egy kódot kell begépelni (pl. a TV-n megjelenőt)",
                "credentials": "Felhasználónév és jelszó vagy kulcs", "press_button": "Meg kell nyomni egy gombot az eszközön",
                "choose_channels": "A csatornák elnevezése", "address": "Az eszköz címét kell megadni"}
QUALITY_TEXT = {"draft": "Kísérleti: a leírásból készült, valódi eszközön még nem futott",
                "bronze": "Valódi eszközön működik az alapfunkció", "silver": "Helyreáll, minden hibakód lefedett, van diagnosztika",
                "gold": "Felfedezés, teljes párosítás, élő vezérlés, minden ismert modell"}


def labels():
    """{"cap.light": ("Fény", "Light"), "sensor.temperature": (...), "prop.on": (...)} from the app's own texts."""
    text = MESSAGES.read_text(encoding="utf-8")
    found = {}
    for key, value in re.findall(r"'((?:cap|sensor|prop)\.[a-z0-9_]+)': '([^']*)'", text):
        found.setdefault(key, []).append(value)
    return {key: (values[0], values[1] if len(values) > 1 else values[0]) for key, values in found.items()}


def _one_of(texts):
    return [{"const": key, "description": text} for key, text in texts.items()]


def manifest_schema():
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: manifest.json",
        "description": "A bekötés leírása (docs/driver-standard.md). A vezérlők a drivers/_core/schema.py szerint ellenőrzik.",
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "name", "version", "transport", "iot_class", "platforms", "pairing", "quality"],
        "properties": {
            "id": {"type": "string", "pattern": "^%s$" % schema.DRIVER_ID.pattern,
                   "description": "A bekötés azonosítója, egyben a mappa neve: kisbetű, szám és _, betűvel kezdve."},
            "name": {"type": "string", "minLength": 1, "maxLength": 120, "description": "A bekötés neve, ahogy a felület mutatja."},
            "description": {"type": "string", "minLength": 1, "description": "Egy-két mondat arról, mit köt be és hogyan."},
            "version": {"type": "integer", "minimum": 1, "description": "A bekötés saját változatszáma (1-től)."},
            "transport": {"oneOf": _one_of({key: TRANSPORT_TEXT.get(key, key) for key in schema.TRANSPORTS}),
                          "description": "Min keresztül beszél a vezérlő az eszközzel."},
            "iot_class": {"oneOf": _one_of({key: IOT_TEXT.get(key, key) for key in schema.IOT_CLASSES}),
                          "description": "Honnan tudja a vezérlő az eszköz állapotát."},
            "platforms": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {"enum": list(schema.PLATFORMS)},
                          "description": "Mely gépeken fut a bekötés (macOS, Linux, Windows).", "default": list(schema.PLATFORMS)},
            "requirements": {"type": "array", "items": {"type": "string", "pattern": "^%s$" % schema.REQUIREMENT.pattern},
                             "description": "Python-csomagok rögzített verzióval (név==verzió). A vezérlőkre a frissítéssel kerülnek, kézi lépés nincs."},
            "discovery": {"type": "array", "description": "Mire figyeljen a közös felfedezés (egy elem = egy forrás).",
                          "items": {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": False, "properties": {
                              "mdns": {"type": "string", "minLength": 1, "description": "mDNS szolgáltatás, pl. _shelly._tcp"},
                              "ble": {"type": "object", "minProperties": 1, "description": "BLE hirdetés, pl. {\"local_name\": \"Triones*\"}"},
                              "udp": {"type": "object", "minProperties": 1, "description": "UDP szórás, pl. {\"port\": 6667}"},
                              "udp_scan": {"type": "object", "required": ["port"], "additionalProperties": False,
                                           "oneOf": [{"required": ["message"]}, {"required": ["query"]}],
                                           "description": "Kérdés szórással (a válaszoló eszközök), pl. {\"port\": 7000, \"message\": \"{\\\"t\\\":\\\"scan\\\"}\"}; bináris kérdésnél {\"port\": 20002, \"query\": \"driver\"} (a meghajtó scan_query(port) függvénye adja)",
                                           "properties": {"port": {"type": "integer", "minimum": 1, "maximum": 65535},
                                                          "message": {"type": "string", "minLength": 1, "maxLength": 200},
                                                          "query": {"const": "driver"},
                                                          "address": {"type": "string", "pattern": r"^2(2[4-9]|3[0-9])\.\d{1,3}\.\d{1,3}\.\d{1,3}$",
                                                                      "description": "Multicast-csoport a szórás helyett, pl. a WS-Discovery 239.255.255.250-je (ONVIF-kamerák)"}}},
                              "dhcp": {"type": "object", "minProperties": 1, "description": "DHCP / ARP, pl. {\"hostname\": \"shelly*\"}"},
                              "ssdp": {"type": "object", "minProperties": 1, "description": "SSDP, pl. {\"st\": \"urn:…\"}"},
                              "zigbee": {"type": "object", "minProperties": 1, "description": "A Zigbee-koordinátor jelentése"}}},
                          "defaultSnippets": [{"label": "mDNS", "body": [{"mdns": "${1:_example._tcp}"}]}]},
            "pairing": {"type": "array", "items": {"oneOf": _one_of({key: PAIRING_TEXT.get(key, key) for key in schema.PAIRING_STEPS})},
                        "description": "A párosítás lépései, sorrendben; a szövegük a strings.hu.json-ban van."},
            "quality": {"oneOf": _one_of({key: QUALITY_TEXT.get(key, key) for key in schema.QUALITY}),
                        "description": "Megbízhatósági szint (docs/driver-standard.md)."},
            "errors": {"type": "object", "description": "Mit mondjon a felület egy hibakódra, angolul (a magyarja a strings.hu.json „errors”-ában).",
                       "propertyNames": {"pattern": "^[a-z_]{1,32}$"},
                       "additionalProperties": {"type": "string", "minLength": 1, "maxLength": 400}},
            "difficulty": {"type": "object", "required": ["level", "note"], "additionalProperties": False,
                       "description": "Mennyire nehéz a felhasználónak bekötni: easy (magától megtalálja, egy kattintás), medium (ügyeskedni kell, pl. kulcsot szerezni), hard (technikai tudás, párosítási nehézségek). A note angolul, a magyarja a strings.hu.json labels-ében.",
                       "properties": {"level": {"enum": ["easy", "medium", "hard"]}, "note": {"type": "string", "minLength": 1, "maxLength": 400}}},
            "account": {"type": "string", "minLength": 1, "maxLength": 40,
                        "description": "A gyártói fiók neve (pl. „TP-Link ID”), ha az eszköz csak azzal enged be: a felvételkor a felület az e-mail-címét és jelszavát kéri, a meghajtó a rekord kulcsában kapja (JSON: username, password)."},
            "account_login": {"enum": ["email", "username", "key"],
                              "description": "Mivel lép be a fiók: e-mail-címmel (a gyártó felhős fiókja, ez az alap), felhasználónévvel (az eszköz saját fiókja, pl. egy kameráé), vagy key: egyetlen titkos kulcs, felhasználónév nélkül (pl. egy mérő visszafejtő kulcsa)."},
            "address_hint": {"type": "string", "minLength": 1, "maxLength": 240,
                             "description": "Angolul: mit kell beírni címnek, ha az eszköz cím alapján vehető fel (a felvételi ablak a mező alatt mutatja; a magyarja a strings.hu.json address_hint-je)."},
            "account_help": {"type": "object", "required": ["text"], "additionalProperties": False,
                             "description": "Akinek még nincs fiókja: hogyan csináljon (a felvételi ablak a fiók mezői alatt mutatja). Angolul; a szöveg magyarja a strings.hu.json account_help-je, a linkek feliratáé a labels-é.",
                             "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 400},
                                            "links": {"type": "array", "maxItems": 4, "items": {
                                                "type": "object", "required": ["label", "url"], "additionalProperties": False,
                                                "properties": {"label": {"type": "string", "minLength": 1, "maxLength": 40},
                                                               "url": {"type": "string", "pattern": "^https://"}}}}}},
            "ui": {"type": "object", "additionalProperties": False, "description": "A felület kiegészítései.",
                   "properties": {"extras": {"type": "array", "items": {"type": "string"}, "description": "Saját felületi elemek azonosítói."}}},
        },
    }


def _summary(spec, names):
    lines = []
    for name, raw in spec.get("properties", {}).items():
        label = names.get("prop." + name, (name,))[0]
        bits = [raw["type"] if raw["type"] != "from_class" else "érték"]
        if "min" in raw or "max" in raw:
            bits.append("%s…%s" % (raw.get("min", ""), raw.get("max", "")))
        if raw.get("unit"):
            bits.append(raw["unit"])
        writable = isinstance(raw.get("access"), list) and "write" in raw["access"]
        lines.append("- `%s` %s: %s%s" % (name, label, " ".join(map(str, bits)), " ✎" if writable else ""))
    for action in spec.get("actions", {}):
        lines.append("- akció: `%s`" % action)
    return "\n".join(lines)


def _capability_variants(names):
    catalog = default_catalog()
    base = {
        "instance": {"type": "integer", "minimum": 1, "maximum": 1024,  # as drivers/_core/address.py MAX_INSTANCE
                     "description": "Ha ugyanaz a funkció kétszer van a csatornán: 1, 2, …"},
        "category": {"enum": list(CATEGORIES), "description": "main: a csempén; config: beállítás; diagnostic: hibakereséshez."},
        "assumed": {"type": "boolean", "description": "Az eszköz nem jelzi vissza ezt az állapotot (pl. infra, egyes BLE-eszközök)."},
        "driver": {"type": "object", "description": "A bekötés saját leképezése (pl. Tuya-adatpontok); a központ nem látja."},
        # A driver's own rules for making it per device from the device's own map (a Tuya device's DP codes).
        "needs": {"type": "array", "items": {"type": "string", "pattern": "^%s$" % ID}, "uniqueItems": True,
                  "description": "Az eszköz saját térképe szerint: ezek a tulajdonságok kellenek, különben a funkció kimarad."},
        "spec_options": {"type": "object", "additionalProperties": {"type": "string", "pattern": "^%s$" % ID},
                         "description": "Az eszköz saját értékeiből álló opció, pl. {\"modes\": \"mode\"}."},
        "spec_range": {"type": "string", "pattern": "^%s$" % ID,
                       "description": "Ennek a tulajdonságnak a tartománya és lépése az eszköz specifikációjából."},
        # What an AI may do with it, over the catalogue's default (drivers/_core/catalog.py check_ai).
        "ai": {"type": "object", "additionalProperties": False, "minProperties": 1,
               "properties": {"read": {"enum": ["allow", "confirm", "deny"]}, "write": {"enum": ["allow", "confirm", "deny"]},
                              "off": {"enum": ["allow", "confirm", "deny"]}, "picture": {"enum": ["allow", "confirm", "deny"]},
                              "reason": {"type": "string", "minLength": 1, "maxLength": 40}},
               "description": "Mit tehet vele egy AI (a katalógus alapértelmezése helyett), indoklással: pl. "
                              "{\"write\": \"deny\", \"off\": \"allow\", \"reason\": \"safety\"}."},
    }
    id_list = {"type": "array", "items": {"type": "string", "pattern": "^%s$" % ID}, "uniqueItems": True}
    variants = []
    for type_name, spec in catalog.capabilities.items():
        hu, en = names.get("cap." + type_name, (type_name, type_name))
        properties = {"type": None, **base}
        for option, kind in spec.get("options", {}).items():
            properties[option] = dict(id_list, description="Lista: %s" % option) if kind == "list" else {"description": option}
        if type_name == "light":
            properties["color_modes"] = {"type": "array", "uniqueItems": True, "minItems": 1,
                                         "items": {"enum": spec["properties"]["color_mode"]["values"]},
                                         "description": "Mit tud a fény: onoff, brightness, rgb, color_temp, rgbw, rgbww."}
        if spec.get("device_classes"):
            properties["device_class"] = {"enum": spec["device_classes"], "description": "Milyen eszköz (a felület ikonja és szövege ebből)."}
        if spec.get("generic"):
            properties.update({
                "label": {"type": "string", "minLength": 1, "description": "A funkció neve, ahogy a felhasználó látja (pl. „Gyerekzár”)."},
                "access": {"type": "array", "uniqueItems": True, "items": {"enum": ["read", "write", "poll"]},
                           "description": "read: olvasható; write: a felhasználó állíthatja; poll: csak lekérdezésre frissül."},
                "min": {"type": "number"}, "max": {"type": "number"}, "step": {"type": "number", "exclusiveMinimum": 0},
                "unit": {"type": "string", "maxLength": 16}, "live": {"type": "boolean", "description": "Húzás közben is küldi (csúszka)."},
                "tile": {"type": "boolean", "description": "A kártyán (widgeten) is látszik, ha az eszköz kártyája kér ilyet (pl. a porszívó hangereje)."},
                "group": {"type": "string", "minLength": 1, "maxLength": 80,
                          "description": "A teljes nézet saját panelje, amelyben a beállítás látszik (pl. „Motion detection”); a magyarja a strings labels-ében."},
            })
        if spec.get("classes"):
            classes = {"%s:%s" % (type_name, key): names.get("sensor." + key, (key,))[0] + (" (%s)" % value["unit"] if value.get("unit") else "")
                       for key, value in spec["classes"].items()}
            properties["type"] = {"oneOf": _one_of(classes), "description": "%s: a mért mennyiség" % hu}
            snippet = {"type": "%s:${1|%s|}" % (type_name, ",".join(spec["classes"]))}
        else:
            properties["type"] = {"const": type_name, "description": "%s (%s)" % (hu, en)}
            snippet = {"type": type_name}
            if type_name == "light":
                snippet["color_modes"] = ["${1|brightness,onoff,rgb,color_temp,rgbw,rgbww|}"]
            elif spec.get("device_classes"):
                snippet["device_class"] = "${1|%s|}" % ",".join(spec["device_classes"])
            elif spec.get("generic"):
                snippet["label"] = "${1:Név}"
                if type_name != "button":
                    snippet["access"] = ["read", "write"]
                if type_name == "number":
                    snippet.update(min="^${2:0}", max="^${3:100}", step="^${4:1}", unit="${5:%}")
                if type_name == "enum":
                    snippet["values"] = ["${2:low}", "${3:high}"]
        variants.append({
            "title": "%s (%s)" % (hu, type_name),
            "markdownDescription": "**%s** (`%s`)\n\n%s" % (hu, type_name, _summary(spec, names)),
            "type": "object", "required": ["type"], "additionalProperties": False, "properties": properties,
            "defaultSnippets": [{"label": "%s (%s)" % (hu, type_name), "description": en, "body": snippet}],
        })
    return variants


def models_schema():
    names = labels()
    channels = {
        "type": "array", "minItems": 1, "description": "Az eszköz csatornái (egy relé, egy lámpa…); egycsatornás eszköznél egy elem.",
        "items": {"type": "object", "required": ["channel", "capabilities"], "additionalProperties": False, "properties": {
            "channel": {"type": "integer", "minimum": 1, "description": "A csatorna száma, 1-től, egyedi."},
            "label": {"type": "string", "description": "A gyártó neve a csatornára (pl. „L1”)."},
            "capabilities": {"type": "array", "minItems": 1, "items": {"$ref": "#/definitions/capability"},
                             "description": "A csatorna funkciói a funkciókatalógusból (drivers/_core/catalog.json)."}}},
        "defaultSnippets": [{"label": "Egy csatorna", "body": [{"channel": 1, "capabilities": [{"type": "${1:switch}"}]}]}],
    }
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: models.json",
        "description": "Modelltábla: melyik modell milyen csatornákat és funkciókat ad (docs/driver-standard.md).",
        "type": "object", "additionalProperties": False, "required": ["models"],
        "definitions": {"capability": {"oneOf": _capability_variants(names)}, "channels": channels},
        "properties": {
            "description": {"type": "string"},
            "templates": {"type": "object", "description": "Közös csatorna-elrendezések; egy modell a uses-szal hivatkozik rájuk.",
                          "additionalProperties": {"$ref": "#/definitions/channels"}},
            "models": {"type": "array", "minItems": 1, "description": "A támogatott modellek.", "items": {
                "type": "object", "required": ["match", "name"], "additionalProperties": False,
                "oneOf": [{"required": ["uses"]}, {"required": ["channels"]}],
                "properties": {
                    "match": {"type": "object", "minProperties": 1, "description": "Mi alapján ismerjük fel (pl. {\"model\": \"…\"}, {\"product\": \"…\"})."},
                    "name": {"type": "string", "minLength": 1, "maxLength": 120, "description": "A modell neve a felületen."},
                    "uses": {"type": "string", "description": "Egy sablon neve a templates közül."},
                    "difficulty": {"type": "object", "required": ["level", "note"], "additionalProperties": False,
                       "description": "Mennyire nehéz a felhasználónak bekötni: easy (magától megtalálja, egy kattintás), medium (ügyeskedni kell, pl. kulcsot szerezni), hard (technikai tudás, párosítási nehézségek). A note angolul, a magyarja a strings.hu.json labels-ében.",
                       "properties": {"level": {"enum": ["easy", "medium", "hard"]}, "note": {"type": "string", "minLength": 1, "maxLength": 400}}},
                    "report_interval": {"type": "integer", "minimum": 10, "maximum": 604800,
                                        "description": "Milyen gyakran jelent a modell (másodperc). A csak mérő eszköz kártyája ebből mondja meg, friss-e a mérése: ha az utolsó jelentés háromszor ennyinél régebbi, figyelmeztet. Ha nincs megadva: 600 (10 perc). Alvó, elemes eszköznél (pl. H&T) az ébredései közti idő."},
                    "setup": {"type": "string", "minLength": 1, "maxLength": 600,
                              "description": "What to do when adding this model, in English (the add dialog shows it; the Hungarian goes into strings.hu.json \"setup\", by model name)."},
                    "channels": {"$ref": "#/definitions/channels"},
                    "quirks": {"type": "array", "description": "Ismert hibák, firmware-tartománnyal.", "items": {
                        "type": "object", "required": ["id"], "additionalProperties": False, "properties": {
                            "id": {"type": "string", "minLength": 1, "maxLength": 64},
                            "firmware": {"type": "string", "description": "Tartomány, pl. \"<1.4\" vagy \">=1.2,<1.5\"."},
                            "assumed": {"type": "boolean", "description": "Ezzel a firmware-rel az állapot feltételezett."},
                            "description": {"type": "string"}}}},
                },
                "defaultSnippets": [{"label": "Új modell", "body": {"match": {"model": "${1:model}"}, "name": "${2:Név}",
                                                                    "channels": [{"channel": 1, "capabilities": [{"type": "${3:switch}"}]}]}}],
            }},
        },
    }


NAMES = {"type": "object", "additionalProperties": {"type": "string", "minLength": 1}}


def strings_schema():
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "Perecix Home driver: strings.hu.json",
        "description": "A bekötés szövegei a felületen, a felhasználó nyelvén.",
        "type": "object", "required": ["name"], "additionalProperties": False,
        "properties": {
            "name": {"type": "string", "minLength": 1, "description": "Az eszköz fajtája a felületen (pl. „Okosaljzat”)."},
            "pairing": {"type": "object", "description": "A párosítási lépések szövege (a manifest pairing listájából).",
                        "propertyNames": {"enum": list(schema.PAIRING_STEPS)}, "additionalProperties": {"type": "string"}},
            "errors": {"type": "object", "description": "Mit mondjon a felület egy hibakódra. Az unreachable kötelező.",
                       "required": ["unreachable"], "propertyNames": {"enum": list(ERROR_CODES)}, "additionalProperties": {"type": "string"}},
            "effects": dict(NAMES, description="Az animációk magyar neve (a light effects listájának azonosítóiból)."),
            "apps": dict(NAMES, description="Az alkalmazások magyar neve (a media apps listájának azonosítóiból)."),
            "values": dict(NAMES, description="A választások (enum) értékeinek magyar neve: azonosító → név (pl. \"low_pressure\": \"Alacsony nyomás\")."),
            "channels": dict(NAMES, description="A csatornák neve a gyártó jelölése szerint (pl. \"th:2\" → „2. hő- és páramérő”)."),
            "classes": dict(NAMES, description="Az eszközfajták (device_class) magyar neve."),
            "setup": dict(NAMES, description="A models.json „setup” szövegének magyarja, modellnév szerint (mit kell tenni a felvételhez)."),
            "title": {"type": "string", "minLength": 1, "description": "A manifest „name” magyarja (a meghajtó neve a felületen)."},
            "description": {"type": "string", "minLength": 1, "description": "A manifest „description” magyarja."},
            "account": {"type": "string", "minLength": 1, "description": "A manifest „account” magyarja (a gyártói fiók neve, pl. „TP-Link-fiók”)."},
            "address_hint": {"type": "string", "minLength": 1, "description": "A manifest „address_hint” magyarja (mit kell beírni címnek)."},
            "account_help": {"type": "string", "minLength": 1, "description": "A manifest „account_help” szövegének magyarja (akinek még nincs fiókja); a linkek felirata a labels-ben."},
            "models": dict(NAMES, description="A models.json modellneveinek magyarja: angol név → magyar név."),
            "labels": dict(NAMES, description="A meghajtó saját angol feliratainak és csatornaneveinek magyarja; {n} helyőrzővel is (\"Input {n}\" → \"Bemenet {n}\")."),
        },
    }


def made():
    return {"manifest.schema.json": manifest_schema(), "models.schema.json": models_schema(), "strings.schema.json": strings_schema()}


def text(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in made().items():
        (OUT / name).write_text(text(value), encoding="utf-8")
        print("wrote devtool/schemas/%s" % name)


if __name__ == "__main__":
    main()
