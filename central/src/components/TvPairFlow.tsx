import {
  Alert, Box, Button, CircularProgress, DialogActions, DialogContent, Stack, Step, StepLabel, Stepper, TextField, Typography, Zoom,
} from '@mui/material';
import ArrowBack from '@mui/icons-material/ArrowBack';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import Refresh from '@mui/icons-material/Refresh';
import Tv from '@mui/icons-material/Tv';
import { useEffect, useRef, useState } from 'react';
import { ApiError, defineMessages, useMessages } from '@george-home/shared-ui';
import type { CentralApi, DiscoveredDevice } from '../data/api';

const messages = defineMessages({
  hu: {
    stepName: 'Név', stepCode: 'Kód a TV-n', stepDone: 'Kész',
    intro: 'Kapcsold be a TV-t, és legyél a közelében: a párosítás indítása után a képernyőjén megjelenik egy 6 karakteres kód. Ezt kell itt beírni, csak egyszer.',
    name: 'Név', nameHelp: 'Ezen a néven jelenik meg a felületen, pl. „Nappali TV”.',
    start: 'Párosítás indítása', starting: 'A TV-hez kapcsolódom…',
    codeIntro: 'Nézd meg a TV képernyőjét: írd be a rajta látható 6 karakteres kódot (számok és A–F betűk).',
    codeLabel: 'Párosító kód, {position}. karakter',
    simulatedScreen: 'A szimulált TV képernyőjén ez a kód látszik:',
    pair: 'Párosítás', pairing: 'Párosítás…', newCode: 'Új kód kérése',
    doneTitle: '{name} csatlakoztatva', doneText: 'A TV megbízik ebben a vezérlőben: mostantól innen be- és kikapcsolható, és a távirányító is működik. A kártyája megjelent a vezérlőnél.',
    back: 'Vissza', cancel: 'Mégse', another: 'Másik eszköz', done: 'Kész',
    error_bad_code: 'Ez nem a TV-n látható kód. Nézd meg újra, és javítsd ki.',
    error_pairing_failed: 'A párosítás nem sikerült. Kérj új kódot: a TV újat mutat.',
    error_pairing_expired: 'A kód lejárt. Kérj újat: a TV új kódot mutat.',
    error_unreachable: 'A vezérlő nem érte el a TV-t. Be van kapcsolva, és ugyanazon a hálózaton van?',
    error_not_visible: 'A vezérlő most nem látja a TV-t a hálózaton. Kapcsold be, és próbáld újra.',
    error_already_added: 'Ez a TV már csatlakoztatva van.',
    error_invalid_name: 'A név 1–80 karakter legyen.',
    errorOther: 'Nem sikerült: {error}',
  },
  en: {
    stepName: 'Name', stepCode: 'Code on the TV', stepDone: 'Done',
    intro: 'Switch the TV on and stay close: once pairing starts, a 6-character code appears on its screen. You type it here, only once.',
    name: 'Name', nameHelp: 'Shown in the app under this name, e.g. “Living room TV”.',
    start: 'Start pairing', starting: 'Connecting to the TV…',
    codeIntro: 'Look at the TV screen: type the 6-character code it shows (digits and letters A–F).',
    codeLabel: 'Pairing code, character {position}',
    simulatedScreen: 'The simulated TV’s screen shows this code:',
    pair: 'Pair', pairing: 'Pairing…', newCode: 'Get a new code',
    doneTitle: '{name} connected', doneText: 'The TV trusts this controller: from now on it can be switched on and off from here, and the remote works too. Its card is shown at the controller.',
    back: 'Back', cancel: 'Cancel', another: 'Another device', done: 'Done',
    error_bad_code: 'That is not the code on the TV. Look again and correct it.',
    error_pairing_failed: 'Pairing failed. Ask for a new code: the TV shows a new one.',
    error_pairing_expired: 'The code expired. Ask for a new one: the TV shows a new code.',
    error_unreachable: 'The controller could not reach the TV. Is it on and on the same network?',
    error_not_visible: 'The controller does not see the TV on the network now. Switch it on and try again.',
    error_already_added: 'This TV is connected already.',
    error_invalid_name: 'The name must be 1–80 characters.',
    errorOther: 'It did not work: {error}',
  },
});

type Text = ReturnType<typeof useMessages<keyof typeof messages.hu>>;
type Stage = 'name' | 'code' | 'done';
const LENGTH = 6;

function failureText(t: Text, reason: unknown) {
  const code = reason instanceof ApiError ? reason.code : undefined;
  if (code && `error_${code}` in messages.hu) return t(`error_${code}` as 'error_bad_code');
  return t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) });
}

/** Six boxes for the code: typing moves on, Backspace goes back, a pasted code fills them all. */
function CodeInput({ value, onChange, disabled, onSubmit, t }: {
  value: string; onChange: (value: string) => void; disabled: boolean; onSubmit: () => void; t: Text;
}) {
  const boxes = useRef<(HTMLInputElement | null)[]>([]);
  useEffect(() => { boxes.current[Math.min(value.length, LENGTH - 1)]?.focus(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const clean = (text: string) => text.toUpperCase().replace(/[^0-9A-F]/g, '');
  function put(position: number, text: string) {
    const chars = clean(text);
    if (!chars) return;
    const next = (value.slice(0, position) + chars).slice(0, LENGTH);
    onChange(next);
    boxes.current[Math.min(next.length, LENGTH - 1)]?.focus();
  }
  return (
    <Stack direction="row" spacing={{ xs: 0.75, sm: 1.25 }} justifyContent="center" sx={{ my: 1 }}>
      {Array.from({ length: LENGTH }, (_, position) => (
        <Box key={position} component="input" ref={(element: HTMLInputElement | null) => { boxes.current[position] = element; }}
          value={value[position] ?? ''} disabled={disabled} inputMode="text" autoComplete="one-time-code" maxLength={LENGTH}
          aria-label={t('codeLabel', { position: position + 1 })}
          onFocus={event => event.currentTarget.select()}
          onChange={event => put(Math.min(position, value.length), event.currentTarget.value.slice(-LENGTH))}
          onPaste={event => { event.preventDefault(); onChange(''); put(0, event.clipboardData.getData('text')); }}
          onKeyDown={event => {
            if (event.key === 'Backspace') {
              event.preventDefault();
              const cut = value[position] ? position : Math.max(0, position - 1);
              onChange(value.slice(0, cut));
              boxes.current[cut]?.focus();
            } else if (event.key === 'ArrowLeft') boxes.current[Math.max(0, position - 1)]?.focus();
            else if (event.key === 'ArrowRight') boxes.current[Math.min(LENGTH - 1, position + 1)]?.focus();
            else if (event.key === 'Enter' && value.length === LENGTH) onSubmit();
          }}
          sx={theme => ({
            width: { xs: 44, sm: 52 }, height: { xs: 56, sm: 64 }, textAlign: 'center', fontSize: { xs: 26, sm: 30 }, fontWeight: 700,
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', textTransform: 'uppercase',
            borderRadius: 2, border: `2px solid ${value[position] ? theme.palette.primary.main : theme.palette.divider}`,
            bgcolor: 'background.paper', color: 'text.primary', outline: 'none', transition: 'border-color 120ms, box-shadow 120ms',
            '&:focus': { borderColor: theme.palette.primary.main, boxShadow: `0 0 0 4px ${theme.palette.primary.main}33` },
            '&:disabled': { opacity: 0.6 },
          })} />
      ))}
    </Stack>
  );
}

/** Pairing an Android TV: a name, the code the TV shows, done. */
export function TvPairFlow({ device, target, api, onBackToList, onConnected, onDone }: {
  device: DiscoveredDevice; target: string; api: CentralApi;
  onBackToList: () => void; onConnected: (name: string) => void; onDone: () => void;
}) {
  const t = useMessages(messages);
  const [stage, setStage] = useState<Stage>('name');
  const [name, setName] = useState(device.name ?? '');
  const [code, setCode] = useState('');
  // A simulated TV has no screen: the code it shows comes back with the start (the dialog shows it instead).
  const [screen, setScreen] = useState<string>();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const stages: Stage[] = ['name', 'code', 'done'];
  const nameOk = name.trim().length > 0 && name.trim().length <= 80;

  async function start() {
    if (!api.startTvPairing) return;
    setWorking(true);
    setError('');
    try {
      const started = await api.startTvPairing(target, device.address);
      setScreen(started ? started.simulated_code : undefined);
      setCode('');
      setStage('code');
    } catch (reason) {
      setError(failureText(t, reason));
    } finally {
      setWorking(false);
    }
  }

  async function pair() {
    if (!api.finishTvPairing || code.length !== LENGTH || working) return;
    setWorking(true);
    setError('');
    try {
      await api.finishTvPairing(target, { address: device.address, code, name: name.trim() });
      setStage('done');
      onConnected(name.trim());
    } catch (reason) {
      setError(failureText(t, reason));
      const failed = reason instanceof ApiError ? reason.code : undefined;
      if (failed === 'bad_code') setCode('');
    } finally {
      setWorking(false);
    }
  }

  return (
    <>
      <DialogContent dividers>
        <Stepper activeStep={stages.indexOf(stage)} alternativeLabel sx={{ mb: 3 }}>
          {stages.map(item => (
            <Step key={item} completed={stages.indexOf(item) < stages.indexOf(stage) || stage === 'done'}>
              <StepLabel>{item === 'name' ? t('stepName') : item === 'code' ? t('stepCode') : t('stepDone')}</StepLabel>
            </Step>
          ))}
        </Stepper>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {stage === 'name' && (
          <Stack spacing={2.5}>
            <Stack direction="row" spacing={2} alignItems="center">
              <Box aria-hidden sx={{ width: 56, height: 56, borderRadius: 2, display: 'grid', placeItems: 'center', flex: 'none',
                bgcolor: 'primary.main', color: 'primary.contrastText' }}>
                <Tv />
              </Box>
              <Box sx={{ minWidth: 0 }}>
                <Typography fontWeight={600} noWrap>{device.name ?? device.product ?? 'Android TV'}</Typography>
                <Typography variant="body2" color="text.secondary" noWrap>
                  {[device.product !== device.name ? device.product : null, device.ip].filter(Boolean).join(' · ')}
                </Typography>
              </Box>
            </Stack>
            <Typography color="text.secondary">{t('intro')}</Typography>
            <TextField label={t('name')} value={name} onChange={event => setName(event.target.value)} helperText={t('nameHelp')}
              autoComplete="off" inputProps={{ maxLength: 80 }} error={name.length > 0 && !nameOk}
              onKeyDown={event => { if (event.key === 'Enter' && nameOk && !working) void start(); }} />
          </Stack>
        )}
        {stage === 'code' && (
          <Stack spacing={2} alignItems="stretch">
            <Typography color="text.secondary">{t('codeIntro')}</Typography>
            {device.simulated && screen && (
              <Alert severity="info" data-testid="simulated-code">
                {t('simulatedScreen')} <Box component="strong" sx={{ fontFamily: 'ui-monospace, Menlo, monospace', letterSpacing: 2 }}>{screen}</Box>
              </Alert>
            )}
            <CodeInput value={code} onChange={value => { setCode(value); setError(''); }} disabled={working} onSubmit={() => void pair()} t={t} />
            <Box sx={{ textAlign: 'center' }}>
              <Button size="small" startIcon={<Refresh />} onClick={() => void start()} disabled={working}>{t('newCode')}</Button>
            </Box>
          </Stack>
        )}
        {stage === 'done' && (
          <Stack alignItems="center" spacing={1.5} sx={{ py: 2, textAlign: 'center' }}>
            <Zoom in><CheckCircleOutline color="success" sx={{ fontSize: 72 }} /></Zoom>
            <Typography variant="h6" component="p">{t('doneTitle', { name: name.trim() })}</Typography>
            <Typography color="text.secondary" sx={{ maxWidth: 440 }}>{t('doneText')}</Typography>
          </Stack>
        )}
      </DialogContent>
      <DialogActions sx={{ flexWrap: 'wrap', gap: 1 }}>
        {stage === 'done' ? (
          <>
            <Button onClick={onBackToList} sx={{ mr: 'auto' }}>{t('another')}</Button>
            <Button variant="contained" onClick={onDone}>{t('done')}</Button>
          </>
        ) : (
          <>
            {stage === 'code' && (
              <Button startIcon={<ArrowBack />} onClick={() => { setStage('name'); setError(''); }} disabled={working} sx={{ mr: 'auto' }}>
                {t('back')}
              </Button>
            )}
            <Button onClick={onBackToList} disabled={working} sx={stage === 'name' ? { mr: 'auto' } : undefined}>{t('cancel')}</Button>
            {stage === 'name' ? (
              <Button variant="contained" onClick={() => void start()} disabled={!nameOk || working}
                startIcon={working ? <CircularProgress size={16} color="inherit" /> : undefined}>
                {working ? t('starting') : t('start')}
              </Button>
            ) : (
              <Button variant="contained" onClick={() => void pair()} disabled={code.length !== LENGTH || working}
                startIcon={working ? <CircularProgress size={16} color="inherit" /> : undefined}>
                {working ? t('pairing') : t('pair')}
              </Button>
            )}
          </>
        )}
      </DialogActions>
    </>
  );
}
