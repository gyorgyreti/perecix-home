import {
  Alert, Box, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
  FormControlLabel, Radio, RadioGroup, Stack, Typography,
} from '@mui/material';
import { useEffect, useState } from 'react';
import { ApiError, defineMessages, useMessages } from '@george-home/shared-ui';
import type { CentralApi, HandoverPreview } from '../data/api';

const messages = defineMessages({
  hu: {
    title: '„{name}” átadása másik vezérlőnek',
    intro: 'Egy eszközt mindig egy vezérlő kezel. Átadás után az új vezérlő kapcsolja és figyeli; az eszköz neve, jelenetei, automatizmusai és jogosultságai vele mennek.',
    loading: 'A vezérlők megnézik, látják-e az eszközt…',
    from: 'Most kezeli: {name}',
    to: 'Ki kezelje ezután?',
    reason_offline: 'offline',
    reason_no_answer: 'nem válaszolt',
    reason_no_driver: 'nincs rajta az eszköz meghajtója',
    reason_not_visible: 'nem látja az eszközt a hálózaton',
    sees: 'látja az eszközt',
    none: 'Nincs másik vezérlő.',
    keeps: 'Megmarad',
    keepsScenes: '{count} jelenet',
    keepsAutomations: '{count} automatizmus',
    keepsAccess: '{count} felhasználó eszközre szóló joga',
    keepsNothing: 'A név és a beállítások (jelenet, automatizmus vagy egyéni jog nem használja).',
    check: 'Átadás után ellenőrizd',
    checkText: 'Az új vezérlő nem feltétlenül kezeli ugyanúgy ezt az eszközt (pl. más mérést vagy funkciót ismer). Átadás után nézd meg, hogy ezek a jelenetek és automatizmusok rendben futnak-e:',
    access: 'Jogosultság',
    accessText: 'Ők a régi vezérlő egészére kaptak jogot, ezért látják ezt az eszközt: {names}.',
    keepAccess: 'Ezt az eszközt továbbra is lássák (a jog eszközre szólóként megmarad)',
    info: 'Tájékoztatás',
    infoText: 'Ezek a régi vezérlőről szólnak, nem az eszközről, ezért nem mozdulnak vele: {names}.',
    offlineSource: 'A mostani vezérlő offline. Az új vezérlő így is átveszi az eszközt; a régi a következő jelentkezésekor engedi el, és akkor jön át az eszköz előzménye is.',
    history: 'Az eszköz előzménye (mikor volt be- és kikapcsolva, elérhető-e) átmásolódik az új vezérlőre.',
    cancel: 'Mégse',
    handOver: 'Átadás',
    working: 'Az új vezérlő kipróbálja az eszközt…',
    done: '„{name}” mostantól: {target}.',
    error_wrong_key: 'Az új vezérlő nem tudott beszélni az eszközzel (a kulcs nem illik).',
    error_unreachable: 'Az eszköz nem válaszolt az új vezérlőnek. Ugyanazon a hálózaton van?',
    error_controller_offline: 'A választott vezérlő offline.',
    error_handover_running: 'Ennek az eszköznek az átadása már folyamatban van.',
    error_driver_unavailable: 'Az új vezérlőn nincs telepítve az eszköz meghajtója.',
    errorOther: 'Nem sikerült: {error}',
  },
  en: {
    title: 'Hand “{name}” over to another controller',
    intro: 'A device is always managed by one controller. After the handover the new controller switches and watches it; the device’s name, scenes, automations and permissions go with it.',
    loading: 'The controllers check whether they see the device…',
    from: 'Managed now by: {name}',
    to: 'Who should manage it from now on?',
    reason_offline: 'offline',
    reason_no_answer: 'did not answer',
    reason_no_driver: 'does not have the device’s driver',
    reason_not_visible: 'does not see the device on its network',
    sees: 'sees the device',
    none: 'There is no other controller.',
    keeps: 'Stays as it is',
    keepsScenes: '{count} scene(s)',
    keepsAutomations: '{count} automation(s)',
    keepsAccess: 'device permissions of {count} user(s)',
    keepsNothing: 'The name and settings (no scene, automation or personal permission uses it).',
    check: 'Check after the handover',
    checkText: 'The new controller may not handle this device in exactly the same way (e.g. it may know other measurements or functions). After the handover, check that these scenes and automations still work:',
    access: 'Permissions',
    accessText: 'They got access to the whole old controller, which is why they see this device: {names}.',
    keepAccess: 'Keep showing them this device (kept as access to the device)',
    info: 'For your information',
    infoText: 'These are about the old controller, not the device, so they do not move with it: {names}.',
    offlineSource: 'The current controller is offline. The new one takes the device over anyway; the old one lets it go when it is next online, and the device’s history comes over then.',
    history: 'The device’s history (when it was on or off, whether it was reachable) is copied to the new controller.',
    cancel: 'Cancel',
    handOver: 'Hand over',
    working: 'The new controller is trying the device…',
    done: '“{name}” is now managed by {target}.',
    error_wrong_key: 'The new controller could not talk to the device (the key does not fit).',
    error_unreachable: 'The device did not answer the new controller. Is it on the same network?',
    error_controller_offline: 'The chosen controller is offline.',
    error_handover_running: 'This device is already being handed over.',
    error_driver_unavailable: 'The device’s driver is not installed on the new controller.',
    errorOther: 'It did not work: {error}',
  },
});

/** Admins: hand a real device to another controller (one at a time manages it). */
export function HandoverDialog({ open, target, deviceId, deviceName, sourceName, api, onClose, onDone, preferred }: {
  open: boolean; target: string; deviceId: string; deviceName: string; sourceName: string; api: CentralApi;
  onClose: () => void; onDone: (text: string, newTarget: string) => void;
  /** The controller to pick first (e.g. "hand it over here" from another controller's device list). */
  preferred?: string;
}) {
  const t = useMessages(messages);
  const [preview, setPreview] = useState<HandoverPreview>();
  const [chosen, setChosen] = useState('');
  const [keepAccess, setKeepAccess] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const describe = (reason: unknown) => {
    const code = reason instanceof ApiError ? reason.code : undefined;
    return code && `error_${code}` in messages.hu ? t(`error_${code}` as 'error_wrong_key')
      : t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) });
  };

  useEffect(() => {
    if (!open || !api.previewHandover) return;
    let active = true;
    setPreview(undefined);
    setError('');
    setKeepAccess(true);
    api.previewHandover(target, deviceId).then(result => {
      if (!active) return;
      setPreview(result);
      setChosen(result.candidates.find(item => item.eligible && item.target === preferred)?.target
        ?? result.candidates.find(item => item.eligible)?.target ?? '');
    }, reason => { if (active) setError(describe(reason)); });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, api, target, deviceId]);

  async function handOver() {
    if (!api.handOverDevice || !chosen) return;
    setBusy(true);
    setError('');
    try {
      await api.handOverDevice(target, deviceId, chosen, keepAccess);
      const name = preview?.candidates.find(item => item.target === chosen)?.name ?? chosen;
      onDone(t('done', { name: deviceName, target: name }), chosen);
    } catch (reason) {
      setError(describe(reason));
    } finally {
      setBusy(false);
    }
  }

  const uses = preview ? [...preview.scenes, ...preview.automations] : [];
  const keeps = preview ? [
    preview.scenes.length ? t('keepsScenes', { count: preview.scenes.length }) : null,
    preview.automations.length ? t('keepsAutomations', { count: preview.automations.length }) : null,
    preview.device_access.length ? t('keepsAccess', { count: preview.device_access.length }) : null,
  ].filter(Boolean) : [];

  return (
    <Dialog open={open} onClose={busy ? undefined : onClose} fullWidth maxWidth="sm" scroll="paper">
      <DialogTitle>{t('title', { name: deviceName })}</DialogTitle>
      <DialogContent dividers>
        <Typography color="text.secondary" mb={2}>{t('intro')}</Typography>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {!preview && !error && (
          <Stack direction="row" spacing={1.5} alignItems="center"><CircularProgress size={20} /><Typography>{t('loading')}</Typography></Stack>
        )}
        {preview && (
          <Stack spacing={2.5}>
            <Box>
              <Typography variant="body2" color="text.secondary">{t('from', { name: sourceName })}</Typography>
              <Typography fontWeight={600} mt={1}>{t('to')}</Typography>
              {preview.candidates.length === 0 ? <Typography color="text.secondary">{t('none')}</Typography> : (
                <RadioGroup value={chosen} onChange={event => setChosen(event.target.value)}>
                  {preview.candidates.map(item => (
                    <FormControlLabel key={item.target} value={item.target} disabled={!item.eligible || busy} control={<Radio />}
                      label={<>{item.name} <Typography component="span" variant="body2" color={item.eligible ? 'success.main' : 'text.secondary'}>
                        · {item.eligible ? t('sees') : t(`reason_${item.reason ?? 'offline'}` as 'reason_offline')}</Typography></>} />
                  ))}
                </RadioGroup>
              )}
            </Box>
            {!preview.source_online && <Alert severity="info">{t('offlineSource')}</Alert>}
            <Box>
              <Typography fontWeight={600}>{t('keeps')}</Typography>
              <Typography color="text.secondary">{keeps.length ? keeps.join(', ') : t('keepsNothing')}</Typography>
              <Typography variant="body2" color="text.secondary" mt={0.5}>{t('history')}</Typography>
            </Box>
            {uses.length > 0 && (
              <Alert severity="warning">
                <Typography fontWeight={600}>{t('check')}</Typography>
                <Typography variant="body2">{t('checkText')}</Typography>
                <Box component="ul" sx={{ m: 0, mt: 0.5, pl: 2.5 }}>{uses.map(name => <li key={name}>{name}</li>)}</Box>
              </Alert>
            )}
            {preview.controller_access.length > 0 && (
              <Box>
                <Typography fontWeight={600}>{t('access')}</Typography>
                <Typography variant="body2" color="text.secondary">{t('accessText', { names: preview.controller_access.join(', ') })}</Typography>
                <FormControlLabel control={<Checkbox checked={keepAccess} onChange={event => setKeepAccess(event.target.checked)} />}
                  label={t('keepAccess')} />
              </Box>
            )}
            {preview.controller_rules.length > 0 && (
              <Alert severity="info">
                <Typography fontWeight={600}>{t('info')}</Typography>
                <Typography variant="body2">{t('infoText', { names: preview.controller_rules.join(', ') })}</Typography>
              </Alert>
            )}
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        {busy && <Stack direction="row" spacing={1} alignItems="center" sx={{ mr: 'auto', pl: 1 }}>
          <CircularProgress size={18} /><Typography variant="body2" color="text.secondary">{t('working')}</Typography></Stack>}
        <Button onClick={onClose} disabled={busy}>{t('cancel')}</Button>
        <Button variant="contained" onClick={() => void handOver()} disabled={busy || !chosen}>{t('handOver')}</Button>
      </DialogActions>
    </Dialog>
  );
}
