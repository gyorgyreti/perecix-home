import ToggleOffOutlined from '@mui/icons-material/ToggleOffOutlined';
import ToggleOn from '@mui/icons-material/ToggleOn';
import PowerOutlined from '@mui/icons-material/PowerOutlined';
import { capabilityViews, defineDevice, defineMessages, describeDevice, type ActuatorDevice } from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    mainSwitch: 'Főkapcsoló', state: 'Állapot', availability: 'Elérhetőség', online: 'Online', offline: 'Offline',
    type: 'Típus', kind: 'Kapcsoló', id: 'Eszközazonosító', on: 'BE', off: 'KI',
    realKind: 'Okosaljzat (Tuya)', power: 'Teljesítmény', voltage: 'Feszültség', current: 'Áramerősség',
    protectedState: 'Védett: nem kapcsolható',
    waiting: 'Várakozik: még nem jelentkezett',
    wrongKey: 'A kulcs nem illik',
  },
  en: {
    mainSwitch: 'Power', state: 'State', availability: 'Availability', online: 'Online', offline: 'Offline',
    type: 'Type', kind: 'Switch', id: 'Device ID', on: 'ON', off: 'OFF',
    realKind: 'Smart plug (Tuya)', power: 'Power', voltage: 'Voltage', current: 'Current',
    protectedState: 'Protected: cannot be switched',
    waiting: 'Waiting: not seen yet',
    wrongKey: 'The key does not fit',
  },
});

/** Small (1×1): state and the switch. */
export const switchDefinition = defineDevice<ActuatorDevice>({
  kindLabel: { hu: messages.hu.kind, en: messages.en.kind },
  // By its device class: a socket shows a plug, anything else a switch.
  icon: (device, online) => {
    const outlet = describeDevice(device).channels[0]?.capabilities.find(item => item.type === 'switch')?.device_class === 'outlet';
    if (outlet) return <PowerOutlined color={online && device.on ? 'warning' : 'disabled'} />;
    return online && device.on ? <ToggleOn color="warning" /> : <ToggleOffOutlined color="disabled" />;
  },
  isActive: device => device.on === true,
  defaultSize: 'small',
  ...capabilityViews<ActuatorDevice>(['small']),  // a switch is one control: the small tile is enough
  analytics: {
    stats: [
      { key: 'on_seconds_total', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, unit: 'duration' },
      { key: 'switch_ons', label: { hu: 'Bekapcsolások', en: 'Times switched on' }, unit: 'count' },
      // Plugs that measure their power (not given for the others).
      { key: 'energy_wh_total', label: { hu: 'Fogyasztás', en: 'Energy used' }, unit: 'wh' },
      { key: 'power_max_w', label: { hu: 'Legnagyobb teljesítmény', en: 'Peak power' }, unit: 'w' },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, unit: 'percent' },
      { key: 'outages', label: { hu: 'Kiesések', en: 'Outages' }, unit: 'count', hideWhen: 0 },
    ],
    charts: [
      { key: 'on_seconds', label: { hu: 'Bekapcsolt idő', en: 'Time on' }, type: 'bar', unit: 'duration', color: 'orange' },
      { key: 'energy_wh', label: { hu: 'Fogyasztás', en: 'Energy used' }, type: 'bar', unit: 'wh', color: 'blue' },
      { key: 'power_avg_w', label: { hu: 'Átlagos teljesítmény', en: 'Average power' }, type: 'line', unit: 'w', color: 'orange', yMin: 0 },
      { key: 'availability_pct', label: { hu: 'Elérhetőség', en: 'Availability' }, type: 'line', unit: 'percent', color: 'teal', yMin: 0, yMax: 100, hideWhenAll: 100 },
    ],
  },
});
