import Lightbulb from '@mui/icons-material/Lightbulb';
import LightbulbOutlined from '@mui/icons-material/LightbulbOutlined';
import { capabilityViews, defineDevice, defineMessages, type ActuatorDevice } from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    kind: 'Lámpa', on: 'BE', off: 'KI', color: 'Szín', pick: '{name}: {color}', effects: 'Animációk',
    effectsHint: 'A szalag maga futtatja őket: nem kell hozzá állandó kapcsolat. Egy szín választása leállítja.',
    speed: 'Sebesség', slow: 'lassú', fast: 'gyors', running: 'fut: {effect}', state: 'Állapot', brightness: 'Fényerő',
    availability: 'Elérhetőség', online: 'Hatótávon belül', offline: 'Nincs hatótávon belül',
    connection: 'Kapcsolat', connectionValue: 'Bluetooth LE, a vezérlő gépéről',
  },
  en: {
    kind: 'Light', on: 'ON', off: 'OFF', color: 'Colour', pick: '{name}: {color}', effects: 'Animations',
    effectsHint: 'The strip runs them by itself: no lasting connection needed. Picking a colour stops one.',
    speed: 'Speed', slow: 'slow', fast: 'fast', running: 'running: {effect}', state: 'State', brightness: 'Brightness',
    availability: 'Availability', online: 'In range', offline: 'Out of range',
    connection: 'Connection', connectionValue: 'Bluetooth LE, from the controller machine',
  },
});

export const ledStripDefinition = defineDevice<ActuatorDevice>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  icon: (device, online) => online && device.on
    ? <Lightbulb sx={{ color: device.effect ? 'warning.main' : device.color ?? 'warning.main' }} />
    : <LightbulbOutlined color="disabled" />,
  isActive: device => device.on === true,
  defaultSize: 'medium',
  ...capabilityViews<ActuatorDevice>(),
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
      { key: 'outages', label: { hu: 'Kiesések', en: 'Outages' }, unit: 'count', hideWhen: 0 },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'orange' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, type: 'line', unit: 'percent', color: 'teal', yMin: 0, yMax: 100, hideWhenAll: 100 },
    ],
  },
  hardware: {
    protocols: ['bluetooth_le'],
    title: { hu: 'Hogyan vezérli a vezérlő?', en: 'How does the controller control it?' },
    paragraphs: [{
      hu: 'A Triones-vezérlő (a HappyLighting alkalmazás eszköze) Bluetooth LE-n, párosítás és kulcs nélkül vezérelhető. A vezérlőgépnek a szalag közelében kell lennie (néhány méter, falon át kevesebb). Az animációkat a szalag maga futtatja, egyetlen paranccsal indulnak. Egyszerre csak egy eszköz kapcsolódhat hozzá: amíg a vezérlő kapcsolata nyitva van (az utolsó parancs után 10 másodpercig), a telefonos alkalmazás nem éri el.',
      en: 'The Triones controller (the HappyLighting app’s device) is controlled over Bluetooth LE, with no pairing or key. The controller machine has to be near the strip (a few metres, less through walls). The strip runs the animations itself; one command starts them. Only one device can connect at a time: while the controller’s connection is open (10 seconds after the last command), the phone app cannot reach it.',
    }],
  },
});
