"""Writes packages/android-tv/src/keycodes.ts: every Android TV key (drivers/androidtv/protocol.ANDROID_KEYCODES)
with its code and a short explanation in Hungarian and English, for the "any key" picker of the TV's full view.

    .venv/bin/python devtool/python/androidtv_keys.py

tests/test_androidtv_driver.py checks that the file matches the protocol (run this after the key list changes).
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from drivers.androidtv import protocol  # noqa: E402

OUT = os.path.join(ROOT, "packages", "android-tv", "src", "keycodes.ts")

# name -> (Hungarian, English); 1-3 words.
WORDS = {
    "unknown": ("Ismeretlen", "Unknown"), "soft_left": ("Bal funkciógomb", "Soft left"),
    "soft_right": ("Jobb funkciógomb", "Soft right"), "home": ("Kezdőképernyő", "Home"), "back": ("Vissza", "Back"),
    "call": ("Hívás", "Call"), "endcall": ("Hívás vége", "End call"), "star": ("Csillag (*)", "Star (*)"),
    "pound": ("Kettőskereszt (#)", "Pound (#)"), "dpad_up": ("Fel", "Up"), "dpad_down": ("Le", "Down"),
    "dpad_left": ("Balra", "Left"), "dpad_right": ("Jobbra", "Right"), "dpad_center": ("OK / kiválasztás", "OK / select"),
    "volume_up": ("Hangerő fel", "Volume up"), "volume_down": ("Hangerő le", "Volume down"), "power": ("Be/ki", "Power"),
    "camera": ("Kamera", "Camera"), "clear": ("Törlés", "Clear"), "comma": ("Vessző", "Comma"), "period": ("Pont", "Period"),
    "alt_left": ("Bal Alt", "Left Alt"), "alt_right": ("Jobb Alt", "Right Alt"), "shift_left": ("Bal Shift", "Left Shift"),
    "shift_right": ("Jobb Shift", "Right Shift"), "tab": ("Tab", "Tab"), "space": ("Szóköz", "Space"),
    "sym": ("Szimbólumok", "Symbols"), "explorer": ("Böngésző", "Browser"), "envelope": ("Levelezés", "Mail"),
    "enter": ("Enter", "Enter"), "del": ("Visszatörlés", "Backspace"), "grave": ("Tompa ékezet (`)", "Grave (`)"),
    "minus": ("Mínusz", "Minus"), "equals": ("Egyenlő", "Equals"), "left_bracket": ("Nyitó szögletes", "Left bracket"),
    "right_bracket": ("Záró szögletes", "Right bracket"), "backslash": ("Fordított per", "Backslash"),
    "semicolon": ("Pontosvessző", "Semicolon"), "apostrophe": ("Aposztróf", "Apostrophe"), "slash": ("Per jel", "Slash"),
    "at": ("Kukac (@)", "At (@)"), "num": ("Szám módosító", "Number modifier"), "headsethook": ("Headset gomb", "Headset hook"),
    "focus": ("Kamera fókusz", "Camera focus"), "plus": ("Plusz", "Plus"), "menu": ("Menü", "Menu"),
    "notification": ("Értesítések", "Notifications"), "search": ("Keresés", "Search"),
    "media_play_pause": ("Lejátszás/szünet", "Play/pause"), "media_stop": ("Leállítás", "Stop"),
    "media_next": ("Következő", "Next"), "media_previous": ("Előző", "Previous"), "media_rewind": ("Visszatekerés", "Rewind"),
    "media_fast_forward": ("Előretekerés", "Fast forward"), "mute": ("Mikrofon némítás", "Mic mute"),
    "page_up": ("Lapozás fel", "Page up"), "page_down": ("Lapozás le", "Page down"), "pictsymbols": ("Emojik", "Emoji"),
    "switch_charset": ("Karakterkészlet", "Character set"), "button_a": ("Játékvezérlő A", "Gamepad A"),
    "button_b": ("Játékvezérlő B", "Gamepad B"), "button_c": ("Játékvezérlő C", "Gamepad C"),
    "button_x": ("Játékvezérlő X", "Gamepad X"), "button_y": ("Játékvezérlő Y", "Gamepad Y"),
    "button_z": ("Játékvezérlő Z", "Gamepad Z"), "button_l1": ("Játékvezérlő L1", "Gamepad L1"),
    "button_r1": ("Játékvezérlő R1", "Gamepad R1"), "button_l2": ("Játékvezérlő L2", "Gamepad L2"),
    "button_r2": ("Játékvezérlő R2", "Gamepad R2"), "button_thumbl": ("Bal kar nyomása", "Left stick press"),
    "button_thumbr": ("Jobb kar nyomása", "Right stick press"), "button_start": ("Játékvezérlő Start", "Gamepad Start"),
    "button_select": ("Játékvezérlő Select", "Gamepad Select"), "button_mode": ("Játékvezérlő Mode", "Gamepad Mode"),
    "escape": ("Esc", "Escape"), "forward_del": ("Törlés előre", "Forward delete"), "ctrl_left": ("Bal Ctrl", "Left Ctrl"),
    "ctrl_right": ("Jobb Ctrl", "Right Ctrl"), "caps_lock": ("Caps Lock", "Caps Lock"), "scroll_lock": ("Scroll Lock", "Scroll Lock"),
    "meta_left": ("Bal Meta", "Left Meta"), "meta_right": ("Jobb Meta", "Right Meta"), "function": ("Fn", "Function"),
    "sysrq": ("Print Screen", "Print Screen"), "break": ("Break / Pause", "Break / Pause"), "move_home": ("Sor eleje", "Line start"),
    "move_end": ("Sor vége", "Line end"), "insert": ("Beszúrás", "Insert"), "forward": ("Előre", "Forward"),
    "media_play": ("Lejátszás", "Play"), "media_pause": ("Szünet", "Pause"), "media_close": ("Média bezárása", "Close media"),
    "media_eject": ("Kiadás", "Eject"), "media_record": ("Felvétel", "Record"), "num_lock": ("Num Lock", "Num Lock"),
    "numpad_divide": ("Számbill. osztás", "Numpad divide"), "numpad_multiply": ("Számbill. szorzás", "Numpad multiply"),
    "numpad_subtract": ("Számbill. mínusz", "Numpad minus"), "numpad_add": ("Számbill. plusz", "Numpad plus"),
    "numpad_dot": ("Számbill. pont", "Numpad dot"), "numpad_comma": ("Számbill. vessző", "Numpad comma"),
    "numpad_enter": ("Számbill. Enter", "Numpad Enter"), "numpad_equals": ("Számbill. egyenlő", "Numpad equals"),
    "numpad_left_paren": ("Számbill. nyitó zárójel", "Numpad ("), "numpad_right_paren": ("Számbill. záró zárójel", "Numpad )"),
    "volume_mute": ("Némítás", "Mute"), "info": ("Információ", "Info"), "channel_up": ("Következő csatorna", "Channel up"),
    "channel_down": ("Előző csatorna", "Channel down"), "zoom_in": ("Nagyítás", "Zoom in"), "zoom_out": ("Kicsinyítés", "Zoom out"),
    "tv": ("TV mód", "TV"), "window": ("Kép a képben", "Picture in picture"), "guide": ("Műsorújság", "Guide"),
    "dvr": ("Felvételek (DVR)", "Recordings (DVR)"), "bookmark": ("Könyvjelző", "Bookmark"), "captions": ("Felirat", "Captions"),
    "settings": ("Beállítások", "Settings"), "tv_power": ("TV be/ki", "TV power"), "tv_input": ("Bemenet (forrás)", "Input (source)"),
    "stb_power": ("Beltéri be/ki", "Set-top box power"), "stb_input": ("Beltéri bemenet", "Set-top box input"),
    "avr_power": ("Erősítő be/ki", "AV receiver power"), "avr_input": ("Erősítő bemenet", "AV receiver input"),
    "prog_red": ("Piros gomb", "Red key"), "prog_green": ("Zöld gomb", "Green key"), "prog_yellow": ("Sárga gomb", "Yellow key"),
    "prog_blue": ("Kék gomb", "Blue key"), "app_switch": ("Legutóbbi alkalmazások", "Recent apps"),
    "language_switch": ("Nyelvváltás", "Language switch"), "manner_mode": ("Néma mód", "Silent mode"),
    "key_3d_mode": ("3D mód", "3D mode"), "contacts": ("Névjegyek", "Contacts"), "calendar": ("Naptár", "Calendar"),
    "music": ("Zene", "Music"), "calculator": ("Számológép", "Calculator"), "zenkaku_hankaku": ("Japán: szélesség", "Japanese: width"),
    "eisu": ("Japán: Eisu", "Japanese: Eisu"), "muhenkan": ("Japán: Muhenkan", "Japanese: Muhenkan"),
    "henkan": ("Japán: Henkan", "Japanese: Henkan"), "katakana_hiragana": ("Japán: kana váltás", "Japanese: kana switch"),
    "yen": ("Jen jel", "Yen sign"), "ro": ("Japán: Ro", "Japanese: Ro"), "kana": ("Japán: Kana", "Japanese: Kana"),
    "assist": ("Asszisztens", "Assistant"), "brightness_down": ("Fényerő le", "Brightness down"),
    "brightness_up": ("Fényerő fel", "Brightness up"), "media_audio_track": ("Hangsáv", "Audio track"),
    "sleep": ("Alvás", "Sleep"), "wakeup": ("Ébresztés", "Wake up"), "pairing": ("Párosítás", "Pairing"),
    "media_top_menu": ("Lemez főmenü", "Disc top menu"), "key_11": ("11-es gomb", "Key 11"), "key_12": ("12-es gomb", "Key 12"),
    "last_channel": ("Előző nézett csatorna", "Last channel"), "tv_data_service": ("Adatszolgáltatás", "Data service"),
    "voice_assist": ("Hangvezérlés", "Voice assist"), "tv_radio_service": ("Rádió", "Radio"), "tv_teletext": ("Teletext", "Teletext"),
    "tv_number_entry": ("Számbevitel", "Number entry"), "tv_terrestrial_analog": ("Földi analóg", "Analog terrestrial"),
    "tv_terrestrial_digital": ("Földi digitális", "Digital terrestrial"), "tv_satellite": ("Műhold", "Satellite"),
    "tv_satellite_bs": ("Műhold BS", "Satellite BS"), "tv_satellite_cs": ("Műhold CS", "Satellite CS"),
    "tv_satellite_service": ("Műholdas szolgáltatás", "Satellite service"), "tv_network": ("Hálózat váltás", "Network switch"),
    "tv_antenna_cable": ("Antenna / kábel", "Antenna / cable"), "tv_input_hdmi_1": ("HDMI 1", "HDMI 1"),
    "tv_input_hdmi_2": ("HDMI 2", "HDMI 2"), "tv_input_hdmi_3": ("HDMI 3", "HDMI 3"), "tv_input_hdmi_4": ("HDMI 4", "HDMI 4"),
    "tv_input_composite_1": ("Kompozit 1", "Composite 1"), "tv_input_composite_2": ("Kompozit 2", "Composite 2"),
    "tv_input_component_1": ("Komponens 1", "Component 1"), "tv_input_component_2": ("Komponens 2", "Component 2"),
    "tv_input_vga_1": ("VGA", "VGA"), "tv_audio_description": ("Hangalámondás", "Audio description"),
    "tv_audio_description_mix_up": ("Hangalámondás hangosabb", "Audio description up"),
    "tv_audio_description_mix_down": ("Hangalámondás halkabb", "Audio description down"),
    "tv_zoom_mode": ("Képarány", "Zoom mode"), "tv_contents_menu": ("Tartalom menü", "Contents menu"),
    "tv_media_context_menu": ("Média menü", "Media menu"), "tv_timer_programming": ("Időzítő", "Timer"),
    "help": ("Súgó", "Help"), "navigate_previous": ("Előző elem", "Previous item"), "navigate_next": ("Következő elem", "Next item"),
    "navigate_in": ("Belépés", "Navigate in"), "navigate_out": ("Kilépés", "Navigate out"),
    "stem_primary": ("Óra fő gomb", "Watch main button"), "stem_1": ("Óra gomb 1", "Watch button 1"),
    "stem_2": ("Óra gomb 2", "Watch button 2"), "stem_3": ("Óra gomb 3", "Watch button 3"),
    "dpad_up_left": ("Balra fel", "Up left"), "dpad_down_left": ("Balra le", "Down left"),
    "dpad_up_right": ("Jobbra fel", "Up right"), "dpad_down_right": ("Jobbra le", "Down right"),
    "media_skip_forward": ("Ugrás előre", "Skip forward"), "media_skip_backward": ("Ugrás vissza", "Skip backward"),
    "media_step_forward": ("Képkocka előre", "Step forward"), "media_step_backward": ("Képkocka vissza", "Step backward"),
    "soft_sleep": ("Készenlét", "Soft sleep"), "cut": ("Kivágás", "Cut"), "copy": ("Másolás", "Copy"), "paste": ("Beillesztés", "Paste"),
    "system_navigation_up": ("Rendszer: fel", "System up"), "system_navigation_down": ("Rendszer: le", "System down"),
    "system_navigation_left": ("Rendszer: balra", "System left"), "system_navigation_right": ("Rendszer: jobbra", "System right"),
    "all_apps": ("Összes alkalmazás", "All apps"), "refresh": ("Frissítés", "Refresh"), "thumbs_up": ("Tetszik", "Thumbs up"),
    "thumbs_down": ("Nem tetszik", "Thumbs down"), "profile_switch": ("Profilváltás", "Profile switch"),
}
SERIES = (  # prefix -> (Hungarian, English) with the number after it
    ("key_", "Számgomb %s", "Digit %s"), ("numpad_", "Számbill. %s", "Numpad %s"), ("button_", "Játékvezérlő %s", "Gamepad %s"),
    ("video_app_", "Videó app %s", "Video app %s"), ("featured_app_", "Kiemelt app %s", "Featured app %s"),
    ("demo_app_", "Demó app %s", "Demo app %s"), ("f", "F%s funkciógomb", "F%s key"),
)


def words(name):
    if name in WORDS:
        return WORDS[name]
    if len(name) == 1 and name.isalpha():
        return ("%s betű" % name.upper(), "Letter %s" % name.upper())
    for prefix, hu, en in SERIES:
        rest = name[len(prefix):]
        if name.startswith(prefix) and rest.isdigit():
            return (hu % rest, en % rest)
    raise SystemExit("no words for " + name)


def android_name(name):
    return (name[4:] if name.startswith("key_") else name).upper()


def main():
    rows = [(android_name(name), code) + words(name) for name, code in sorted(protocol.ANDROID_KEYCODES.items(), key=lambda item: item[1])]
    lines = ["/** Generated by devtool/python/androidtv_keys.py from drivers/androidtv/protocol.py: do not edit by hand. */",
             "/** Every Android TV key: [Android name (KEYCODE_ without the prefix), code, Hungarian, English]. */",
             "export const ANDROID_KEYS: readonly (readonly [string, number, string, string])[] = ["]
    lines += ["  %s," % json.dumps(list(row), ensure_ascii=False) for row in rows]
    lines.append("];")
    with open(OUT, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")
    print("%d keys -> %s" % (len(rows), os.path.relpath(OUT, ROOT)))


if __name__ == "__main__":
    main()
