/** The words of the schemas (devtool/schemas, in English) in the user's language, for the palette and the Inspector. */
import { capabilityMessages, type Language, type Translate } from '@george-home/shared-ui';

export type CapabilityWords = Translate<keyof typeof capabilityMessages.hu>;

/** "Light (light)", "Temperature (°C)": the feature's own name in the user's language, what is in the brackets kept. */
export function schemaLabel(words: CapabilityWords, type: string, english: string) {
  const [name, sensor] = type.split(':');
  const key = (sensor ? `sensor.${sensor}` : `cap.${name}`) as keyof typeof capabilityMessages.hu;
  return key in capabilityMessages.hu ? words(key) + (/ \([^)]*\)$/.exec(english)?.[0] ?? '') : english;
}

/** The Hungarian of the fields' explanations, by the field (devtool/python/schemas.py has the English). */
const HUNGARIAN: Readonly<Record<string, string>> = {
  instance: 'Ha ugyanaz a funkció kétszer van a csatornán: 1, 2, …',
  category: 'main: a csempén; config: beállítás; diagnostic: hibakereséshez.',
  assumed: 'Az eszköz nem jelzi vissza ezt az állapotot (pl. infra, egyes BLE-eszközök).',
  needs: 'Az eszköz saját térképe szerint: ezek a tulajdonságok kellenek, különben a funkció kimarad.',
  spec_options: 'Az eszköz saját értékeiből álló opció, pl. {"modes": "mode"}.',
  spec_range: 'Ennek a tulajdonságnak a tartománya és lépése az eszköz specifikációjából.',
  ai: 'Mit tehet vele egy AI (a katalógus alapértelmezése helyett), indoklással: pl. {"write": "deny", "off": "allow", "reason": "safety"}.',
  device_class: 'Milyen eszköz (a felület ikonja és szövege ebből).',
  color_modes: 'Mit tud a fény: onoff, brightness, rgb, color_temp, rgbw, rgbww.',
  label: 'A funkció neve, ahogy a felhasználó látja (pl. „Gyerekzár”).',
  access: 'read: olvasható; write: a felhasználó állíthatja; poll: csak lekérdezésre frissül.',
  live: 'Húzás közben is küldi (csúszka).',
  tile: 'A kártyán (widgeten) is látszik, ha az eszköz kártyája kér ilyet (pl. a porszívó hangereje).',
  group: 'A teljes nézet saját panelje, amelyben a beállítás látszik (pl. „Motion detection”); a magyarja a strings labels-ében.',
};

/** A field's explanation; one the schema only names ("label" of a button) is its name in both languages. */
export function schemaDescription(language: Language, field: string, english: string | undefined) {
  if (language !== 'hu' || english === undefined || english === field) return english;
  return english === `List: ${field}` ? `Lista: ${field}` : HUNGARIAN[field] ?? english;
}
