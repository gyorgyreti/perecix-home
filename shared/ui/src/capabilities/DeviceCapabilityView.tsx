/**
 * Layer 3: a device's view put together from its channels and capabilities. The tile shows the `main`
 * capabilities; the full view adds `config` (settings) and `diagnostic` ones. A single-channel device shows
 * no channel headings.
 */
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Stack, Tab, Tabs, Typography } from '@mui/material';
import { useState } from 'react';
import { Panel, PanelGroupTitle, PanelRows, StatGrid, StatTile } from '../components/Panel';
import { useI18n, useMessages } from '../i18n';
import { capabilityMessages } from './messages';
import { CapabilityView, capabilityLabel, hasRechargeableBattery, itemReadings, readOnlyItem, VacuumTile, type ViewSize } from './capabilityViews';
import type { CapabilityV1, DeviceV1, PropertyValue } from './model';
import { CameraTalk, CameraTile, lensAccess, type CameraAccess } from './cameraViews';
import { LensBoard } from './LensBoard';
import { CameraPlayback, EventList, PlaybackBar, type PlaybackLens } from './playback';
import { driverChannelHeading } from './driverData';

export interface CapabilityAddress {
  device: string;
  channel: number;
  capability: string;
  instance?: number;
}

export interface DeviceCapabilityViewProps {
  device: DeviceV1;
  size: ViewSize;
  disabled?: boolean;
  onSet: (address: CapabilityAddress, values: Record<string, PropertyValue>) => void;
  onLive?: (address: CapabilityAddress, values: Record<string, PropertyValue>) => void;
  onAction: (address: CapabilityAddress, action: string, args: Record<string, PropertyValue>) => void;
  valueLabels?: Record<string, string>;
  /** Switching on still works while it looks offline (a TV in deep standby: the controller wakes it over Cast). */
  wakeable?: boolean;
  /** A camera's pictures, bound to this device by the platform. */
  camera?: CameraAccess;
  /** Admins: the installer's settings (option "installer") can be changed, each after a question; others see them only. */
  installer?: boolean;
}

/** "d-123/2/switch" (the display form of an address). */
export function addressText(address: CapabilityAddress) {
  const capability = address.instance && address.instance !== 1 ? `${address.capability}#${address.instance}` : address.capability;
  return `${address.device}/${address.channel}/${capability}`;
}

/** An installer's setting (a grid protection limit, a battery's voltages): read-only but for admins, asked first. */
const isInstaller = (item: CapabilityV1) => item.options?.installer === true;

// Main controls that say what they are themselves (a power sign, a vacuum's state, a picture): no heading over them.
const SELF_TELLING = new Set(['switch', 'media', 'vacuum', 'camera', 'event']);

export function DeviceCapabilityView({ device, size, disabled, onSet, onLive, onAction, valueLabels, wakeable, camera, installer }: DeviceCapabilityViewProps) {
  const t = useMessages(capabilityMessages);
  const { language } = useI18n();
  // An installer's setting changed: asked first (what, to which value); sent only on yes.
  const [asking, setAsking] = useState<{ address: CapabilityAddress; values: Record<string, PropertyValue>; text: string } | null>(null);
  // A camera with more lenses: the lens whose settings are shown under the pictures.
  const [lensTab, setLensTab] = useState<number | null>(null);
  const full = size === 'full';
  const rechargeable = hasRechargeableBattery(device.channels);
  const off = disabled || device.online === false || device.access === 'view' || device.protected === true;
  // A button's presses only tell (no control): on a tile they show only when the device has nothing else to show.
  const controls = device.channels.some(channel => channel.capabilities.some(item => item.category === 'main' && item.type !== 'event'));
  const items = (capabilities: CapabilityV1[], category: string) => capabilities.filter(item => item.category === category
    && (full || item.type !== 'event' || !controls));
  // Channels with something to show at this size (the device's own diagnostics channel only in the full view).
  const shown = device.channels.filter(channel => full ? channel.capabilities.length > 0 : items(channel.capabilities, 'main').length > 0);
  const several = shown.length > 1;

  // A robot vacuum's tile is its own (the state, the battery and the buttons compact, its main choices under them).
  const vacuumChannel = full ? undefined : device.channels.find(channel => channel.capabilities.some(item =>
    item.type === 'vacuum' && (item.category ?? 'main') === 'main'));
  if (vacuumChannel && size !== 'full') {
    const vacuum = vacuumChannel.capabilities.find(item => item.type === 'vacuum')!;
    const address = (item: CapabilityV1): CapabilityAddress => ({ device: device.id, channel: vacuumChannel.index,
      capability: item.type, instance: item.instance });
    return (
      <VacuumTile vacuum={vacuum} size={size as 'small' | 'medium' | 'large'} valueLabels={valueLabels}
        disabled={off || vacuumChannel.access === 'view'}
        battery={vacuumChannel.capabilities.find(item => item.type === 'sensor:battery')}
        choices={vacuumChannel.capabilities.filter(item => item.type === 'enum' && (item.options?.tile === true || (item.category ?? 'main') === 'main'))}
        extras={vacuumChannel.capabilities.filter(item => item.options?.tile === true && item.type !== 'enum')}
        onSet={(item, values) => onSet(address(item), values)} onAction={(item, action) => onAction(address(item), action, {})} />
    );
  }

  // A camera's tile is its own: the picture fills it (privacy and the last event on it, the PTZ steps under it).
  const cameraChannel = full ? undefined : device.channels.find(channel => channel.capabilities.some(item =>
    item.type === 'camera' && (item.category ?? 'main') === 'main'));
  if (cameraChannel && size !== 'full') {
    const lensTile = (lensChannel: typeof cameraChannel) => {
      const address = (item: CapabilityV1): CapabilityAddress => ({ device: device.id, channel: lensChannel.index,
        capability: item.type, instance: item.instance });
      const find = (type: string) => lensChannel.capabilities.find(item => item.type === type);
      return (
        <CameraTile key={lensChannel.index} camera={find('camera')!} ptz={find('ptz')} event={find('event')} size={size as 'small' | 'medium' | 'large'}
          disabled={off || lensChannel.access === 'view'} access={lensAccess(camera, lensChannel.index)} valueLabels={valueLabels}
          onSet={(item, values) => onSet(address(item), values)} onAction={(item, action, args) => onAction(address(item), action, args)} />
      );
    };
    // A camera with more lenses (a CW100 Dual): the whole device's tile shows every lens, side by side (a tile of
    // one lens is its channel's own).
    const lensChannels = device.channels.filter(channel => channel.capabilities.some(item =>
      item.type === 'camera' && (item.category ?? 'main') === 'main'));
    if (lensChannels.length > 1 && size !== 'small') {
      return (
        <Box data-testid="camera-tile-lenses" sx={{ display: 'grid', gap: 1, flex: 1, minHeight: 0,
          gridTemplateColumns: `repeat(${Math.min(lensChannels.length, 2)}, minmax(0, 1fr))` }}>
          {lensChannels.map(lensTile)}
        </Box>
      );
    }
    return lensTile(cameraChannel);
  }

  const render = (channelIndex: number, channelName: string, item: CapabilityV1, heading = true, cameraPart?: 'picture' | 'settings' | 'common' | 'lens') => {
    // A channel the user may only view (access given per channel or by tag) keeps its controls disabled; an
    // installer's setting too, but for an admin.
    const asks = isInstaller(item);
    const channelOff = off || device.channels.find(channel => channel.index === channelIndex)?.access === 'view' || (asks && !installer);
    const address: CapabilityAddress = { device: device.id, channel: channelIndex, capability: item.type, instance: item.instance };
    // A camera's picture carries its channel's pan and tilt (its arrows over the picture, its presets under it).
    const settingsPart = cameraPart !== undefined && cameraPart !== 'picture';  // its settings, not its picture
    const ptz = item.type === 'camera' && !settingsPart
      ? device.channels.find(channel => channel.index === channelIndex)?.capabilities.find(other => other.type === 'ptz') : undefined;
    const set = asks ? (values: Record<string, PropertyValue>) => setAsking({ address, values, text: t('installerConfirmText', {
      name: typeof item.options?.label === 'string' ? item.options.label : capabilityLabel(t, item.type, rechargeable),
      value: Object.values(values).map(value => `${value}${typeof item.options?.unit === 'string' ? ` ${item.options.unit}` : ''}`).join(', ') }) })
      : (values: Record<string, PropertyValue>) => onSet(address, values);
    return (
      <Stack key={`${addressText(address)}${settingsPart ? `#${cameraPart}` : ''}`} gap={0.5}
        {...(settingsPart ? { 'data-settings-of': addressText(address) } : { 'data-address': addressText(address) })}>
        {/* A generic feature with its own name ("Valve open") says what it is; its kind ("State") would not. */}
        {/* A sensor's diagnostic reading (battery, signal) is one quiet line of its own, named there. */}
        {full && heading && typeof item.options?.label !== 'string' && !(item.type.startsWith('sensor:') && (item.category ?? 'main') !== 'main')
          && <Typography variant="overline" color="text.secondary">{capabilityLabel(t, item.type, rechargeable)}</Typography>}
        <CapabilityView item={item} name={channelName} size={size} disabled={channelOff} valueLabels={valueLabels} camera={lensAccess(camera, channelIndex)}
          cameraPart={cameraPart}
          ptz={ptz && { item: ptz, onAction: (action, args) => onAction({ ...address, capability: ptz.type, instance: ptz.instance }, action, args) }}
          rechargeable={rechargeable}
          wakeable={wakeable && device.access !== 'view' && device.protected !== true}
          onSet={set} onLive={onLive && !asks ? values => onLive(address, values) : undefined}
          onAction={(action, args) => onAction(address, action, args)} />
        {/* Asked while it sleeps (a battery sensor): it goes out at its next wake. */}
        {device.queued?.includes(addressText(address).slice(device.id.length + 1))
          && <Typography variant="caption" color="warning.main" data-testid="queued-until-wake">{t('queuedUntilWake')}</Typography>}
      </Stack>
    );
  };

  // A tile has a fixed height: the small one shows the first main capability only.
  if (size === 'small') {
    const channel = shown[0];
    const first = channel && items(channel.capabilities, 'main')[0];
    if (!first) return <Typography variant="body2" color="text.secondary">{t('noCapabilities')}</Typography>;
    // Offline: the control stays, disabled (the state line above it says the last known state).
    return render(channel.index, channel.name ?? device.name ?? device.id, first);
  }

  if (full) {
    // The page: each channel's main controls on a large panel, then its readings as tiles, its settings as rows
    // and its buttons; a channel with one thing only (a wall switch's input) is a small card in a grid.
    const groups = device.channels.map(channel => {
      const channelName = channel.name ?? device.name ?? device.id;
      const all = items(channel.capabilities, 'main').concat(items(channel.capabilities, 'config'), items(channel.capabilities, 'diagnostic'))
        .filter(item => !isInstaller(item));
      if (!all.length) return null;
      // A reading in a driver's panel ("Memory card") is a row of that panel, and only while it has a value.
      const grouped = (item: CapabilityV1) => typeof item.options?.group === 'string';
      const readings = all.filter(item => readOnlyItem(item) && !grouped(item));
      const panelReadings = all.filter(item => readOnlyItem(item) && grouped(item));
      const buttons = all.filter(item => !readOnlyItem(item) && item.type === 'button');
      // A camera's pan and tilt are on its picture (CameraView), not a control of their own.
      const onPicture = all.some(item => item.type === 'camera') ? all.filter(item => item.type === 'ptz') : [];
      const main = all.filter(item => !readOnlyItem(item) && !buttons.includes(item) && (item.category ?? 'main') === 'main'
        && !onPicture.includes(item));
      const settings = all.filter(item => (panelReadings.includes(item)  // in the driver's own order
        ? Object.values(item.state).some(value => value !== null && value !== undefined)
        : !readOnlyItem(item) && !buttons.includes(item) && !main.includes(item) && !onPicture.includes(item)));
      return { channel, channelName, main, readings, settings, buttons, single: all.length === 1 };
    }).filter((group): group is NonNullable<typeof group> => group !== null);
    // The installer's settings of every channel: one panel at the end, with what they are and who may change them.
    const installers = device.channels.flatMap(channel => channel.capabilities.filter(isInstaller)
      .map(item => ({ channel, item })));
    if (!groups.length && !installers.length) return <Typography color="text.secondary">{t('noCapabilities')}</Typography>;
    // A channel's heading: its name, else its driver's own word for it (a meter's "Gas meter"), else its number.
    const headingOf = (channel: (typeof groups)[number]['channel']) => channel.name ?? driverChannelHeading(device.driver, channel.label, language);
    const titleOf = (group: (typeof groups)[number]) => headingOf(group.channel) ?? (group.channel.index === 1 ? null : t('channel', { n: group.channel.index }));
    const tile = (group: (typeof groups)[number], item: CapabilityV1) => {
      const address: CapabilityAddress = { device: device.id, channel: group.channel.index, capability: item.type, instance: item.instance };
      return itemReadings(t, item, valueLabels, rechargeable).map(reading => (
        <StatTile key={`${addressText(address)}/${reading.key}`} data-address={addressText(address)} label={reading.label}
          value={reading.value} tone={reading.tone} progress={reading.progress} />
      ));
    };
    const panelView = (group: (typeof groups)[number], panel: ReturnType<typeof panelsOf>[number], of: string | null = null) => {
      const name = panel.title ?? (panel.settings.length ? t('settings') : t('panelActions'));
      return (
        <Panel key={`${group.channel.index}/${panel.title ?? (panel.settings.length ? '#settings' : '#buttons')}`} title={of ? `${of} · ${name}` : name}>
          <Stack gap={1.5}>
            {panel.settings.length > 0 && <PanelRows>{panel.settings.map(item => render(group.channel.index, group.channelName, item))}</PanelRows>}
            {panel.buttons.length > 0 && (
              <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
                {panel.buttons.map(item => render(group.channel.index, group.channelName, item, false))}
              </Stack>
            )}
          </Stack>
        </Panel>
      );
    };
    // A camera with more lenses (a CW100 Dual): their pictures in one box, each lens's own settings on its tab.
    const cameraOf = (group: (typeof groups)[number]) => group.main.find(item => item.type === 'camera');
    const lenses = groups.filter(cameraOf).length > 1 ? groups.filter(cameraOf) : [];
    const singles = groups.filter(group => !lenses.includes(group) && group.single && groups.length > 2
      && !group.main.some(item => ['camera', 'vacuum', 'light'].includes(item.type)));
    const rest = groups.filter(group => !singles.includes(group) && !lenses.includes(group));
    const lens = lenses.find(group => group.channel.index === lensTab) ?? lenses[0];
    const talker = lenses.find(group => (cameraOf(group)!.options?.supported as string[] | undefined)?.includes('talk'));
    const lensTitle = (group: (typeof groups)[number]) => titleOf(group) ?? t('channel', { n: group.channel.index });
    // A lens channel's other things (a light, readings, untitled settings and buttons): the first lens's are the
    // camera's (shown once with its common settings), a further lens's on its tab.
    // A lens's events are its own (on its tab, the first lens's too).
    const lensEvents = (group: (typeof groups)[number]) => group.main.filter(item => item.type === 'event')
      .map(item => render(group.channel.index, group.channelName, item, !SELF_TELLING.has(item.type)));
    const extras = (group: (typeof groups)[number]) => (
      <>
        {group.main.filter(item => item !== cameraOf(group) && item.type !== 'event').map(item => render(group.channel.index, group.channelName, item,
          !SELF_TELLING.has(item.type)))}
        {group.readings.length > 0 && <StatGrid>{group.readings.flatMap(item => tile(group, item))}</StatGrid>}
        {panelsOf(group.settings, group.buttons).filter(panel => panel.title === null).map(panel => (
          <Stack key={panel.settings.length ? 'settings' : 'buttons'} gap={1}>
            <Typography variant="overline" color="text.secondary">{panel.settings.length ? t('settings') : t('panelActions')}</Typography>
            {panel.settings.length > 0 && <PanelRows>{panel.settings.map(item => render(group.channel.index, group.channelName, item))}</PanelRows>}
            {panel.buttons.length > 0 && (
              <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
                {panel.buttons.map(item => render(group.channel.index, group.channelName, item, false))}
              </Stack>
            )}
          </Stack>
        ))}
      </>
    );
    // The lenses with recordings (on the controller or the camera's own storage): played back together.
    const played: PlaybackLens[] = groups.flatMap(group => {
      const item = cameraOf(group);
      const access = lensAccess(camera, group.channel.index);
      const supported = (item?.options?.supported as string[] | undefined) ?? [];
      return item && access?.recordings && (supported.includes('record') || supported.includes('playback'))
        ? [{ channel: group.channel.index, title: lensTitle(group), access, item }] : [];
    });
    // A clip ended or an event came: the recordings are read again.
    const changed = played.map(lens => `${String(lens.item.state.state)}|${String(lens.item.state.last_event_at)}`).join(',');
    const page = (
      <Stack gap={2.5}>
        {device.online === false && <Typography variant="body2" color="text.secondary">{t('offline')}</Typography>}
        {lens && (
          <Panel hero title={t('cameras')} data-testid="camera-lenses">
            <Stack gap={2}>
              <LensBoard access={camera?.lenses}
                // The speaker is the device's: one button over all its pictures.
                action={talker && <CameraTalk item={cameraOf(talker)!} access={lensAccess(camera, talker.channel.index)}
                  disabled={off || talker.channel.access === 'view'} />}
                lenses={lenses.map(group => ({ channel: group.channel.index, title: lensTitle(group),
                  picture: render(group.channel.index, group.channelName, cameraOf(group)!, false, 'picture') }))} />
              {played.length > 0 && <PlaybackBar />}
              {played.length > 0 && (
                <Stack gap={1} data-testid="camera-events">
                  <Typography variant="overline" color="text.secondary">{t('events.title')}</Typography>
                  <EventList valueLabels={valueLabels} />
                </Stack>
              )}
            </Stack>
          </Panel>
        )}
        {lens && (
          <Panel title={t('camerasSettings')} data-testid="camera-lens-settings">
          {/* What is the camera's (on, motion, recording, preload, streams, copies, its light and its other settings):
              once, from its first lens; each lens's own (its picture's turn and flip, its events) on its tab. */}
          <Stack gap={2} data-testid="camera-common-settings" mb={3}>
            {render(lenses[0].channel.index, lenses[0].channelName, cameraOf(lenses[0])!, false, 'common')}
            {extras(lenses[0])}
          </Stack>
          <Box>
            <Typography variant="overline" color="text.secondary">{t('lensesOwn')}</Typography>
            <Tabs value={lens.channel.index} onChange={(_, value: number) => setLensTab(value)} variant="scrollable"
              aria-label={t('camerasSettings')} sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }}>
              {lenses.map(group => (
                <Tab key={group.channel.index} value={group.channel.index} data-testid={`lens-tab-${group.channel.index}`}
                  label={lensTitle(group)} />
              ))}
            </Tabs>
            <Stack gap={2} data-testid="lens-settings" data-channel={lens.channel.index}>
              {render(lens.channel.index, lens.channelName, cameraOf(lens)!, false, 'lens')}
              {lensEvents(lens)}
              {lens !== lenses[0] && extras(lens)}
            </Stack>
          </Box>
          </Panel>
        )}
        {lenses.flatMap(group => panelsOf(group.settings, group.buttons)
          .filter(panel => panel.title !== null)
          .map(panel => panelView(group, panel, group.channel.index === 1 ? null : lensTitle(group))))}
        {singles.length > 0 && (
          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(240px, 1fr))' } }}>
            {singles.map(group => (
              <Panel key={group.channel.index} title={headingOf(group.channel) ?? t('channel', { n: group.channel.index })}>
                {group.readings.length ? <StatGrid min={120}>{group.readings.flatMap(item => tile(group, item))}</StatGrid>
                  : [...group.main, ...group.settings, ...group.buttons].map(item => render(group.channel.index, group.channelName, item, false))}
              </Panel>
            ))}
          </Box>
        )}
        {rest.length >= 3 && (
          // Many channels (a Hue bridge's lamps and sensors): one card each, side by side where there is room.
          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', lg: 'repeat(2, minmax(0, 1fr))' }, alignItems: 'start' }}>
            {rest.map(group => (
              <Panel key={group.channel.index} title={headingOf(group.channel) ?? t('channel', { n: group.channel.index })}>
                <Stack gap={2} divider={<Divider flexItem />}>
                  {group.main.length > 0 && (
                    <Stack gap={2}>{group.main.map(item => render(group.channel.index, group.channelName, item,
                      group.main.length > 1 && !SELF_TELLING.has(item.type)))}</Stack>
                  )}
                  {group.readings.length > 0 && <StatGrid min={120}>{group.readings.flatMap(item => tile(group, item))}</StatGrid>}
                  {group.settings.length > 0 && (
                    <PanelRows>{group.settings.map(item => render(group.channel.index, group.channelName, item))}</PanelRows>
                  )}
                  {group.buttons.length > 0 && (
                    <Stack direction="row" gap={1} flexWrap="wrap" useFlexGap>
                      {group.buttons.map(item => render(group.channel.index, group.channelName, item, false))}
                    </Stack>
                  )}
                </Stack>
              </Panel>
            ))}
          </Box>
        )}
        {rest.length < 3 && rest.map(group => {
          const title = titleOf(group);
          // With two channels (a camera's two lenses) the driver's named panels ("Picture", "Memory card") are the
          // whole device's: they come after both channels, so the second one is not pushed far down the page.
          const panels = panelsOf(group.settings, group.buttons).filter(panel => rest.length === 1 || panel.title === null);
          return (
            <Stack key={group.channel.index} gap={1.5}>
              {title && rest.length > 1 && <PanelGroupTitle>{title}</PanelGroupTitle>}
              {group.main.length > 0 && (
                <Panel hero>
                  <Stack gap={2.5}>{group.main.map(item => render(group.channel.index, group.channelName, item,
                    group.main.length > 1 && !SELF_TELLING.has(item.type)))}</Stack>
                </Panel>
              )}
              {group.readings.length > 0 && (
                <Panel title={t('panelStatus')}>
                  <StatGrid>{group.readings.flatMap(item => tile(group, item))}</StatGrid>
                </Panel>
              )}
              {panels.map(panel => panelView(group, panel))}
            </Stack>
          );
        })}
        {rest.length === 2 && rest.flatMap(group => panelsOf(group.settings, group.buttons)
          .filter(panel => panel.title !== null)
          .map(panel => panelView(group, panel, group.channel.index === 1 ? null : titleOf(group))))}
        {installers.length > 0 && (
          <Panel title={t('installerSettings')} data-testid="installer-settings">
            <Stack gap={1.5}>
              <Alert severity="warning" variant="outlined">
                {t('installerWarning')}{installer ? '' : ` ${t('installerAdminsOnly')}`}
              </Alert>
              <PanelRows>{installers.map(({ channel, item }) => render(channel.index, channel.name ?? device.name ?? device.id, item))}</PanelRows>
            </Stack>
          </Panel>
        )}
        <Dialog open={asking !== null} onClose={() => setAsking(null)} fullWidth maxWidth="xs">
          <DialogTitle>{t('installerConfirmTitle')}</DialogTitle>
          <DialogContent><Typography>{asking?.text}</Typography></DialogContent>
          <DialogActions>
            <Button onClick={() => setAsking(null)}>{t('confirmNo')}</Button>
            <Button color="warning" variant="contained" onClick={() => {
              if (asking) onSet(asking.address, asking.values);
              setAsking(null);
            }}>{t('confirmYes')}</Button>
          </DialogActions>
        </Dialog>
      </Stack>
    );
    return played.length ? <CameraPlayback lenses={played} changed={changed} disabled={off}>{page}</CameraPlayback> : page;
  }

  const sections = device.channels.map(channel => {
    const channelName = channel.name ?? device.name ?? device.id;
    // The medium tile has room for one control per channel (a cover's buttons, not its meter too).
    const main = items(channel.capabilities, 'main').slice(0, size === 'medium' ? 1 : undefined);
    const extra = full ? [...items(channel.capabilities, 'config'), ...items(channel.capabilities, 'diagnostic')] : [];
    if (!main.length && !extra.length) return null;
    return (
      <Stack key={channel.index} gap={1.5}>
        {several && (
          <Typography variant={full ? 'subtitle1' : 'body2'} fontWeight={600}>
            {channel.name ?? t('channel', { n: channel.index })}
          </Typography>
        )}
        {main.map(item => render(channel.index, channelName, item))}
        {extra.length > 0 && <Divider />}
        {extra.map(item => render(channel.index, channelName, item))}
      </Stack>
    );
  }).filter(Boolean);

  if (!sections.length) return <Typography color="text.secondary">{t('noCapabilities')}</Typography>;
  return (
    <Stack gap={full ? 3 : 1.5} divider={several && full ? <Divider flexItem /> : undefined}>
      {device.online === false && full && <Typography variant="body2" color="text.secondary">{t('offline')}</Typography>}
      {sections}
    </Stack>
  );
}

/** A channel's settings and buttons by their driver's panels (the "group" option, e.g. "Motion detection"), in the
 * order they first come; those without one in the usual "Settings" and, after it, "Actions" (title null). */
function panelsOf(settings: CapabilityV1[], buttons: CapabilityV1[]) {
  const groupOf = (item: CapabilityV1) => (typeof item.options?.group === 'string' ? item.options.group : null);
  const panels: { title: string | null; settings: CapabilityV1[]; buttons: CapabilityV1[] }[] = [];
  const panel = (title: string | null, kind: 'settings' | 'buttons') => {
    // Ungrouped settings and ungrouped buttons stay two panels ("Settings", "Actions"), as before.
    const key = title ?? `#${kind}`;
    let found = panels.find(item => (item.title ?? `#${item.settings.length ? 'settings' : 'buttons'}`) === key);
    if (!found) panels.push(found = { title, settings: [], buttons: [] });
    return found;
  };
  for (const item of settings) panel(groupOf(item), 'settings').settings.push(item);
  for (const item of buttons) panel(groupOf(item), 'buttons').buttons.push(item);
  // The ungrouped ones first (what the device itself is), its own panels after them, the actions last.
  const rank = (item: (typeof panels)[number]) => (item.title !== null ? 1 : item.settings.length ? 0 : 2);
  return panels.map((item, index) => ({ item, index })).sort((a, b) => rank(a.item) - rank(b.item) || a.index - b.index).map(({ item }) => item);
}
