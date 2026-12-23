import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Button, Chip, CircularProgress, IconButton, List, ListItem, ListItemText,
  MenuItem, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import AddCircleOutline from '@mui/icons-material/AddCircleOutline';
import ExpandMore from '@mui/icons-material/ExpandMore';
import RouterOutlined from '@mui/icons-material/RouterOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import WifiOffOutlined from '@mui/icons-material/WifiOffOutlined';
import { useState } from 'react';
import { ApiError, defineMessages, driverModelName, driverTitle, useI18n, useMessages } from '@george-home/shared-ui';
import { shortDeviceName } from '@george-home/shared-ui';
import { DifficultyChip } from './DifficultyChip';
import type { CentralApi, DiscoveredDevice, Simulator } from '../data/api';

const messages = defineMessages({
  hu: {
    title: 'Szimulált eszköz',
    hint: 'Egy meghajtó saját mockja a választott modellként: a valódi meghajtókód fut, csak a túloldalon nincs eszköz. Kipróbáláshoz, fejlesztéshez. Az állapota a vezérlő újraindításakor alaphelyzetbe áll.',
    driver: 'Meghajtó',
    model: 'Modell',
    name: 'Név',
    add: 'Felvétel',
    adding: 'Felvétel…',
    experimental: 'Kísérleti',
    unavailable: 'Ez a vezérlő még nem tud szimulált eszközt felvenni (régebbi verzió).',
    error_unknown_driver: 'Ennek a meghajtónak nincs szimulációja ezen a vezérlőn.',
    error_unknown_model: 'Ez a modell nem szerepel a meghajtó modelltáblájában.',
    error_invalid_name: 'A név 1–80 karakter legyen.',
    error_invalid_password: 'A jelszó 1–100 karakter legyen.',
    error_too_many: 'A szimulált hálózaton már sok eszköz vár: vegyél fel vagy vegyél le néhányat.',
    errorOther: 'Nem sikerült: {error}',
    modeDirect: 'Közvetlenül', modeNetwork: 'A szimulált hálózatra',
    networkHint: 'A szimulált hálózatra tett eszközt a vezérlő a „Felfedezve” listában találja meg, és a felvétele a meghajtó saját párosításán megy át (Tuya: helyi kulcs; Shelly: jelszó, ha védett; Android TV: a kód; Hue: a bridge gombja; Gree: kulcskérés).',
    password: 'Jelszó (nem kötelező)', passwordHint: 'Ha megadod, a szimulált Shelly jelszóval védett: a felvételkor kérni fogja.',
    protocol: 'Protokoll', protocolMemory: 'Memóriában (gyors)',
    protocolHint: 'Egy verzióval a dugalj a valódi helyi kapcsolaton át beszél (titkosítás, 3.4/3.5-nél munkamenetkulcs).',
    place: 'Hálózatra tétel', placing: 'Hálózatra teszem…',
    placed: 'A szimulált hálózaton (még nincs felvéve)', via: 'Bluetooth-proxyn át: {name}', unplace: 'Levétel a hálózatról',
  },
  en: {
    title: 'Simulated device',
    hint: 'A driver’s own mock as the chosen model: the real driver code runs, there is just no device at the far end. For trying things out and development. Its state starts afresh when the controller restarts.',
    driver: 'Driver',
    model: 'Model',
    name: 'Name',
    add: 'Add',
    adding: 'Adding…',
    experimental: 'Experimental',
    unavailable: 'This controller cannot add simulated devices yet (older version).',
    error_unknown_driver: 'This driver has no simulation on this controller.',
    error_unknown_model: 'This model is not in the driver’s model table.',
    error_invalid_name: 'The name is 1–80 characters.',
    error_invalid_password: 'The password is 1–100 characters.',
    error_too_many: 'Many devices wait on the simulated network already: add or remove some.',
    errorOther: 'It did not work: {error}',
    modeDirect: 'Directly', modeNetwork: 'Onto the simulated network',
    networkHint: 'A device put on the simulated network is found by the controller in the “Found” list, and adding it goes through the driver’s own pairing (Tuya: the local key; Shelly: the password when protected; Android TV: the code; Hue: the bridge’s button; Gree: the key request).',
    password: 'Password (optional)', passwordHint: 'When given, the simulated Shelly is password protected: adding it asks for it.',
    protocol: 'Protocol', protocolMemory: 'In memory (quick)',
    protocolHint: 'With a version the plug speaks over the real local link (encryption, a session key on 3.4/3.5).',
    place: 'Put on the network', placing: 'Putting it on the network…',
    placed: 'On the simulated network (not added yet)', via: 'Through the Bluetooth proxy {name}', unplace: 'Take off the network',
  },
});

/** Adds a driver's mock as a simulated device on a controller (admins, in the add-device dialog). */
export function SimulateDevice({ target, simulators, placed, api, onAdded, onPlaced }: {
  target: string; simulators: Simulator[] | undefined; api: CentralApi; onAdded: (name: string) => void;
  /** What waits on the controller's simulated network (from its discovery). */
  placed?: DiscoveredDevice[];
  /** Something was put on (or taken off) the simulated network: the list is to be read again. */
  onPlaced?: () => void;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [mode, setMode] = useState<'direct' | 'network'>('direct');
  const [password, setPassword] = useState('');
  const [protocol, setProtocol] = useState('');
  const network = mode === 'network' && !!api.placeSimulatedDevice;
  const [driver, setDriver] = useState('');
  const [model, setModel] = useState('');
  const [name, setName] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const chosen = simulators?.find(item => item.driver === driver);
  const ready = !!chosen && chosen.models.includes(model) && !working
    && (network ? true : name.trim().length > 0 && !!api.simulateDevice);

  function pickDriver(value: string) {
    const next = simulators?.find(item => item.driver === value);
    setDriver(value);
    setModel(next?.models[0] ?? '');
    setName(current => current || shortDeviceName(driverModelName(value, next?.models[0] ?? '', language)));
  }

  function pickModel(value: string) {
    // The name follows the model until it was typed by hand.
    if (name === shortDeviceName(driverModelName(driver, model, language))) setName(shortDeviceName(driverModelName(driver, value, language)));
    setModel(value);
  }

  async function add() {
    if (!ready) return;
    setWorking(true);
    setError('');
    try {
      if (network && api.placeSimulatedDevice) {
        await api.placeSimulatedDevice(target, { driver, model, ...(driver === 'shelly' && password ? { password } : {}),
          ...(protocol && chosen?.protocol_models?.includes(model) ? { protocol } : {}) });
        setPassword('');
        onPlaced?.();
        return;
      }
      if (!api.simulateDevice) return;
      await api.simulateDevice(target, { driver, model, name: name.trim() });
      onAdded(name.trim());
      setName('');
      setDriver('');
      setModel('');
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : undefined;
      setError(code && `error_${code}` in messages.hu ? t(`error_${code}` as 'error_unknown_driver')
        : t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setWorking(false);
    }
  }

  async function unplace(address: string) {
    if (!api.unplaceSimulatedDevice) return;
    try {
      await api.unplaceSimulatedDevice(target, address);
      onPlaced?.();
    } catch (reason) {
      setError(t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) }));
    }
  }

  return (
    <Accordion disableGutters variant="outlined" sx={{ mt: 2, '&:before': { display: 'none' } }} data-testid="simulate-device">
      <AccordionSummary expandIcon={<ExpandMore />}>
        <Stack direction="row" spacing={1} alignItems="center"><ScienceOutlined fontSize="small" /><Typography>{t('title')}</Typography></Stack>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" color="text.secondary" mb={2}>{t('hint')}</Typography>
        {!simulators?.length ? <Alert severity="info">{t('unavailable')}</Alert> : (
          <Stack spacing={2}>
            {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
            {api.placeSimulatedDevice && (
              <ToggleButtonGroup exclusive size="small" value={mode} onChange={(_, value) => value && setMode(value)} fullWidth>
                <ToggleButton value="direct"><AddCircleOutline fontSize="small" sx={{ mr: 1 }} />{t('modeDirect')}</ToggleButton>
                <ToggleButton value="network"><RouterOutlined fontSize="small" sx={{ mr: 1 }} />{t('modeNetwork')}</ToggleButton>
              </ToggleButtonGroup>
            )}
            {network && <Typography variant="body2" color="text.secondary">{t('networkHint')}</Typography>}
            <TextField select size="small" label={t('driver')} value={driver} onChange={event => pickDriver(event.target.value)}>
              {simulators.map(item => (
                <MenuItem key={item.driver} value={item.driver}>
                  {driverTitle(item.driver, item.name, language)}
                  {item.quality === 'draft' && <Chip size="small" variant="outlined" color="warning" label={t('experimental')} sx={{ ml: 1, height: 20 }} />}
                </MenuItem>
              ))}
            </TextField>
            <TextField select size="small" label={t('model')} value={model} disabled={!chosen} onChange={event => pickModel(event.target.value)}>
              {(chosen?.models ?? []).map(item => (
                <MenuItem key={item} value={item}>{driverModelName(driver, item, language)}<DifficultyChip driver={driver} model={item} decorative /></MenuItem>
              ))}
            </TextField>
            {!network && (
              <TextField size="small" label={t('name')} value={name} disabled={!chosen} inputProps={{ maxLength: 80 }}
                onChange={event => setName(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') void add(); }} />
            )}
            {network && driver === 'shelly' && (
              <TextField size="small" label={t('password')} value={password} helperText={t('passwordHint')} autoComplete="off"
                inputProps={{ maxLength: 100, spellCheck: false, 'data-lpignore': 'true' }} onChange={event => setPassword(event.target.value)} />
            )}
            {network && chosen?.protocol_models?.includes(model) && (
              <TextField select size="small" label={t('protocol')} value={protocol} helperText={t('protocolHint')}
                onChange={event => setProtocol(event.target.value)} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
                <MenuItem value="">{t('protocolMemory')}</MenuItem>
                {(chosen.protocols ?? []).map(item => <MenuItem key={item} value={item}>{item}</MenuItem>)}
              </TextField>
            )}
            <Stack direction="row" justifyContent="flex-end">
              <Button variant="contained" disabled={!ready} onClick={() => void add()}
                startIcon={working ? <CircularProgress size={16} /> : undefined}>
                {network ? (working ? t('placing') : t('place')) : working ? t('adding') : t('add')}
              </Button>
            </Stack>
            {!!placed?.length && (
              <Stack>
                <Typography variant="subtitle2">{t('placed')}</Typography>
                <List dense disablePadding>
                  {placed.map(item => (
                    <ListItem key={item.address} disableGutters secondaryAction={api.unplaceSimulatedDevice && (
                      <Tooltip title={t('unplace')}>
                        <IconButton edge="end" aria-label={t('unplace')} onClick={() => void unplace(item.address)}><WifiOffOutlined /></IconButton>
                      </Tooltip>
                    )}>
                      <ListItemText primary={driverModelName(item.driver, item.product ?? item.driver, language)} secondary={item.via ? `${item.address} · ${t('via', { name: item.via })}` : item.address} />
                    </ListItem>
                  ))}
                </List>
              </Stack>
            )}
          </Stack>
        )}
      </AccordionDetails>
    </Accordion>
  );
}
