/** Why a scene or an automation does not go over to the other system (Home Assistant or Perecix Home), and what is a
 * little different about one that does: by the codes of server/ha_rules.py and boot/migration/rules.py. The web UI and the
 * boot drive's page (boot/drive/page) say the same. "{what}": the device, the tag or the scene it is about. */
export type RuleKind = 'scene' | 'automation' | 'script';
export interface StayingRule { kind: RuleKind; name: string; reason: string; what?: string | null }

const texts = {
  hu: {
    kind_scene: 'jelenet', kind_automation: 'automatizmus', kind_script: 'szkript',
    device: 'olyan eszközt használ, ami nem jön át: {what}', device_gone: 'olyan eszközt használ, ami már nincs meg', part: '{what}: ezt a részét a másik rendszerben nem találom',
    unit: '{what}: a másik rendszerben más mértékegységben van', scene_part: '{what}: ezt a beállítást a másik rendszerben egy jelenet nem tudja',
    setting: '{what}: ezt a beállítást a másik rendszerben másképp kell megadni', trigger: 'az indító feltétele a másik rendszerben nem ugyanezt jelentené',
    scene: 'a jelenete nem jön át', template: 'kiszámolt érték vagy sablon van benne', label: '„{what}”: ez a címke itt máson is rajta van',
    own_version: 'itt már van belőle egy, az maradt',
    // Home Assistant -> Perecix Home
    transition: 'lassú átmenet van benne, ezt a Perecix Home még nem tudja', empty: 'nincs benne semmi, ami történne', blueprint: 'tervrajzból (blueprint) készült',
    several_triggers: 'több indítója van, a Perecix Home-ban egy lehet', condition: 'az időn kívül más feltétele is van', mode: 'várakozás közben újraindulhat, ilyet a Perecix Home nem tud',
    action: 'olyan lépés van benne, amilyet a Perecix Home nem tud', whole_area: 'egy egész szobát, eszközt vagy címkét kapcsol', phone: 'a Home Assistant telefonos értesítését küldi',
    script: 'a Perecix Home-ban nincsenek szkriptek', elsewhere: 'a Home Assistantban nem a szerkesztőjében készült', loop: 'egy másikkal körbe-körbe indítanák egymást',
    not_accepted: 'olyan érték van benne, amit ez az eszköz a Perecix Home-ban nem fogad el',
    // Perecix Home -> Home Assistant
    tag_in_scene: 'a „{what}” címke minden eszközét kapcsolja, ezt a Home Assistantban egy jelenet nem tudja',
    light_unsaid: '{what}: a fényerejét vagy a színét bekapcsolás nélkül állítja, ez a Home Assistantban bekapcsolná', loop_limit: 'percenkénti korlátja van, ilyen a Home Assistantban nincs',
    wait_until: 'egy adott napig vár, ilyen lépés a Home Assistantban nincs', recipients: 'kiválasztott embereknek szól, a Home Assistantban mindenki látná',
    picture: 'kameraképet küld', controller: 'a Perecix Home vezérlőjét figyeli',
    note_returns: 'akkor is elindul, amikor az eszköz újra elérhető lesz, és épp ilyen állapotban van', note_percent: 'a fényerő határa egész százalékra kerekítve',
    note_off: 'ki van kapcsolva, ahogy eddig is',
  },
  en: {
    kind_scene: 'scene', kind_automation: 'automation', kind_script: 'script',
    device: 'it uses a device that does not go over: {what}', device_gone: 'it uses a device that is gone', part: '{what}: I cannot find this part of it in the other system',
    unit: '{what}: it has another unit in the other system', scene_part: '{what}: a scene cannot set this in the other system',
    setting: '{what}: this setting has to be given in another way in the other system', trigger: 'what starts it would not mean the same in the other system',
    scene: 'its scene does not go over', template: 'it has a calculated value or a template in it', label: '“{what}”: this tag is on other things here too',
    own_version: 'there is one here already, that has stayed',
    transition: 'it changes slowly, which Perecix Home cannot do yet', empty: 'there is nothing in it to do', blueprint: 'it was made from a blueprint',
    several_triggers: 'more than one thing starts it, in Perecix Home only one can', condition: 'it has a condition besides the time', mode: 'it can start again while it waits, which Perecix Home cannot do',
    action: 'it has a step that Perecix Home does not know', whole_area: 'it switches a whole room, device or label', phone: 'it sends Home Assistant’s phone notification',
    script: 'Perecix Home has no scripts', elsewhere: 'it was not made in Home Assistant’s editor', loop: 'it and another one would keep starting each other',
    not_accepted: 'it has a value that this device does not take in Perecix Home',
    tag_in_scene: 'it switches everything with the tag “{what}”, which a scene cannot do in Home Assistant',
    light_unsaid: '{what}: it sets the brightness or colour without switching it on, which would switch it on in Home Assistant', loop_limit: 'it has a limit per minute, which Home Assistant does not have',
    wait_until: 'it waits until a given day, Home Assistant has no such step', recipients: 'it is for chosen people, everybody would see it in Home Assistant',
    picture: 'it sends a camera’s picture', controller: 'it watches a controller of Perecix Home',
    note_returns: 'it also starts when the device can be reached again and is in this state', note_percent: 'its brightness limit is rounded to a whole percent',
    note_off: 'switched off, as it was',
  },
} satisfies Record<string, Record<string, string>>;

type Code = keyof typeof texts.hu;

/** "Evening (automation)" */
export const ruleTitle = (language: 'hu' | 'en', rule: { kind: RuleKind; name: string }) => `${rule.name} (${texts[language][`kind_${rule.kind}`]})`;

export function whyItStays(language: 'hu' | 'en', { reason, what }: { reason: string; what?: string | null }) {
  const said = texts[language];
  return (reason in said ? said[reason as Code] : said.not_accepted).replace('{what}', what ?? '?');
}

export const ruleNotes = (language: 'hu' | 'en', rule: { notes: string[]; enabled: boolean }) =>
  [...rule.notes, ...(rule.enabled ? [] : ['off'])].map(code => texts[language][`note_${code}` as Code]).filter(Boolean).join('; ');
