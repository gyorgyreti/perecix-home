import { copyText, selectText } from '../copyText';
import {
  Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton,
  Radio, RadioGroup, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography,
} from '@mui/material';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import ContentCopy from '@mui/icons-material/ContentCopy';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, defineMessages, useMessages, type Controller } from '@george-home/shared-ui';
import type { CentralApi, PairingOffer } from '../data/api';

const messages = defineMessages({
  hu: {
    title: 'Vezérlő hozzáadása',
    kindReal: 'Valódi gép (Mac, PC, Raspberry Pi, Linux)',
    kindRealHint: 'Egy gép az otthoni hálózaton, ami eszközöket kezel. Python vagy más előtelepítés nem kell rá.',
    kindSimulated: 'Szimulált vezérlő (fejlesztéshez)',
    kindSimulatedHint: 'Mock eszközökkel, ezen a gépen futtatva.',
    installCardTitle: 'Telepítés a gépre',
    installCardText: 'Ez a vezérlő még nem jelentkezett be. Ha a telepítés félbemaradt, vagy újra kell telepíteni (pl. másik gépre), kérj új párosító kódot.',
    installCardButton: 'Párosító kód és parancs',
    name: 'Név',
    namePlaceholder: 'Pl. Mac (nappali)',
    cancel: 'Mégse',
    next: 'Tovább',
    close: 'Bezárás',
    pairTitle: '„{name}” párosítása',
    code: 'Párosító kód',
    expires: 'Érvényes még {minutes} percig, egyszer használható.',
    expired: 'A kód lejárt.',
    newCode: 'Új kód',
    step1: 'Nyisd meg a gépen a Terminált (Macen: Cmd + Szóköz, majd „Terminál”).',
    step1Windows: 'Nyisd meg a PC-n a PowerShellt (Start menü, írd be: „PowerShell”). Rendszergazdai jog nem kell.',
    system: 'A gép rendszere',
    systemUnix: 'macOS / Linux',
    systemWindows: 'Windows',
    windowsUnavailable: 'Ehhez a címhez nem adható Windows-parancs. Nyisd meg a felületet a központ hálózati címén (pl. http://192.168.0.213:8795).',
    step2: 'Másold be ezt a parancsot, és nyomj Entert:',
    step3: 'Pár perc alatt letölti a központtól (kb. 30 MB), a saját mappájába telepíti, párosít, és szolgáltatásként elindul. Ez az ablak magától jelzi, ha kész.',
    copy: 'Másolás',
    copied: 'Kimásolva',
    localhostWarning: 'A parancs most csak erre a gépre mutat (127.0.0.1). Nyisd meg a felületet a hálózati címén (pl. http://192.168.0.213:8765), vagy indítsd a központot --lan-address kapcsolóval.',
    network: 'A gép ugyanazon az otthoni hálózaton legyen, mint a központ.',
    waiting: 'Várakozás a gépre…',
    connected: '„{name}” csatlakozott',
    connectedHint: 'Megjelent a vezérlők között; most már eszközöket csatlakoztathatsz hozzá.',
    uninstall: 'Eltávolítás a gépről később: sh ~/Library/Application\\ Support/GeorgeHome/uninstall.sh (Linuxon: ~/.local/share/george-home/uninstall.sh).',
    uninstallWindows: 'Eltávolítás a PC-ről később, PowerShellben: powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\\GeorgeHome\\uninstall.ps1". A vezérlő bejelentkezéskor indul, és a bejelentkezett felhasználóval fut.',
    errorOther: 'Nem sikerült: {error}',
  },
  en: {
    title: 'Add a controller',
    kindReal: 'A real machine (Mac, PC, Raspberry Pi, Linux)',
    kindRealHint: 'A machine on the home network that manages devices. Nothing has to be installed on it first.',
    kindSimulated: 'Simulated controller (for development)',
    kindSimulatedHint: 'With mock devices, run on this machine.',
    installCardTitle: 'Install on the machine',
    installCardText: 'This controller has not reported in yet. If the install stopped half way, or it has to be installed again (e.g. on another machine), get a new pairing code.',
    installCardButton: 'Pairing code and command',
    name: 'Name',
    namePlaceholder: 'E.g. Mac (living room)',
    cancel: 'Cancel',
    next: 'Next',
    close: 'Close',
    pairTitle: 'Pair “{name}”',
    code: 'Pairing code',
    expires: 'Valid for {minutes} more minutes, once.',
    expired: 'The code has expired.',
    newCode: 'New code',
    step1: 'Open the Terminal on the machine (on a Mac: Cmd + Space, then “Terminal”).',
    step1Windows: 'Open PowerShell on the PC (Start menu, type “PowerShell”). No administrator rights are needed.',
    system: 'The machine’s system',
    systemUnix: 'macOS / Linux',
    systemWindows: 'Windows',
    windowsUnavailable: 'No Windows command can be given for this address. Open the app on the central’s network address (e.g. http://192.168.0.213:8795).',
    step2: 'Paste this command and press Enter:',
    step3: 'In a few minutes it downloads from the central (about 30 MB), installs into its own folder, pairs and starts as a service. This window shows when it is done.',
    copy: 'Copy',
    copied: 'Copied',
    localhostWarning: 'The command points at this machine only (127.0.0.1). Open the app on its network address (e.g. http://192.168.0.213:8765), or start the central with --lan-address.',
    network: 'The machine has to be on the same home network as the central.',
    waiting: 'Waiting for the machine…',
    connected: '“{name}” is connected',
    connectedHint: 'It is among the controllers now; you can connect devices to it.',
    uninstall: 'To remove it from the machine later: sh ~/Library/Application\\ Support/GeorgeHome/uninstall.sh (on Linux: ~/.local/share/george-home/uninstall.sh).',
    uninstallWindows: 'To remove it from the PC later, in PowerShell: powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\\GeorgeHome\\uninstall.ps1". The controller starts at sign-in and runs as the signed-in user.',
    errorOther: 'It did not work: {error}',
  },
});

/** Admins: add a controller – a real machine paired with a one-time code, or a simulated one. */
export function AddControllerDialog({ open, api, controllers, onClose, onAddSimulated, pairFor }: {
  open: boolean; api: CentralApi; controllers: Controller[]; onClose: () => void;
  onAddSimulated: (name: string) => Promise<void>;
  /** An existing machine's controller to (re)install: a new code at once, no form. */
  pairFor?: { id: string; name: string };
}) {
  const t = useMessages(messages);
  const [kind, setKind] = useState<'real' | 'simulated'>(api.addRealController ? 'real' : 'simulated');
  const [name, setName] = useState('');
  const [offer, setOffer] = useState<PairingOffer>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  // The new machine's system: its own command (a Windows PC: PowerShell; a Mac, a Pi, Linux: a shell).
  const [system, setSystem] = useState<'unix' | 'windows'>('unix');
  const windows = system === 'windows';
  const command = offer ? (windows ? offer.windows_command ?? null : offer.command) : null;
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    if (!open) return;
    setName(pairFor?.name ?? '');
    setOffer(undefined);
    setError('');
    setKind(api.addRealController ? 'real' : 'simulated');
    if (pairFor && api.newPairingCode) {
      api.newPairingCode(pairFor.id).then(next => setOffer({ ...next, name: pairFor.name }),
        reason => setError(t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) })));
    }
  }, [open, api, pairFor, t]);
  useEffect(() => {
    if (!offer) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [offer]);

  // Connected: it started after this code was given (a running controller being reinstalled is not "joined" yet).
  const issuedAt = offer ? offer.expires_at - 15 * 60 - 5 : 0;
  const joined = offer && controllers.find(item => item.id === offer.id && item.online
    && (item.system?.started_at ?? 0) >= issuedAt);
  const left = offer ? Math.max(0, Math.ceil((offer.expires_at * 1000 - now) / 60000)) : 0;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      if (kind === 'real' && api.addRealController) {
        setOffer(await api.addRealController(name.trim()));
      } else {
        await onAddSimulated(name.trim());
        onClose();
      }
    } catch (reason) {
      setError(t('errorOther', { error: reason instanceof ApiError || reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setBusy(false);
    }
  }

  async function renew() {
    if (!offer || !api.newPairingCode) return;
    setBusy(true);
    try {
      setOffer({ ...(await api.newPairingCode(offer.id)), name: offer.name });
    } catch (reason) {
      setError(t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth={offer ? 'sm' : 'xs'}
      PaperProps={offer ? undefined : { component: 'form', onSubmit: submit }}>
      <DialogTitle>{offer ? t('pairTitle', { name: offer.name ?? name }) : t('title')}</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {!offer && pairFor ? (
          <CircularProgress size={24} />
        ) : !offer ? (
          <Stack spacing={2} pt={0.5}>
            <RadioGroup value={kind} onChange={event => setKind(event.target.value as 'real' | 'simulated')}>
              {api.addRealController && (
                <FormControlLabel value="real" control={<Radio />} sx={{ alignItems: 'flex-start', mb: 1 }}
                  label={<Box pt={0.75}><Typography>{t('kindReal')}</Typography>
                    <Typography variant="body2" color="text.secondary">{t('kindRealHint')}</Typography></Box>} />
              )}
              <FormControlLabel value="simulated" control={<Radio />} sx={{ alignItems: 'flex-start' }}
                label={<Box pt={0.75}><Typography>{t('kindSimulated')}</Typography>
                  <Typography variant="body2" color="text.secondary">{t('kindSimulatedHint')}</Typography></Box>} />
            </RadioGroup>
            <TextField autoFocus fullWidth label={t('name')} placeholder={t('namePlaceholder')} value={name}
              onChange={event => setName(event.target.value)} slotProps={{ htmlInput: { maxLength: 80 } }} />
          </Stack>
        ) : joined ? (
          <Stack alignItems="center" spacing={1.5} sx={{ py: 3, textAlign: 'center' }}>
            <CheckCircleOutline color="success" sx={{ fontSize: 64 }} />
            <Typography variant="h6" component="p">{t('connected', { name: joined.name })}</Typography>
            <Typography color="text.secondary">{t('connectedHint')}</Typography>
          </Stack>
        ) : (
          <Stack spacing={2}>
            <Box>
              <Typography variant="body2" color="text.secondary">{t('code')}</Typography>
              <Typography variant="h4" component="p" sx={{ fontFamily: 'monospace', letterSpacing: 2 }}>{offer.code}</Typography>
              <Typography variant="body2" color={left ? 'text.secondary' : 'error'}>{left ? t('expires', { minutes: left }) : t('expired')}</Typography>
            </Box>
            {!offer.lan && <Alert severity="warning">{t('localhostWarning')}</Alert>}
            <ToggleButtonGroup exclusive size="small" value={system} aria-label={t('system')}
              onChange={(_, next: 'unix' | 'windows' | null) => { if (next) { setSystem(next); setCopied(false); } }}>
              <ToggleButton value="unix" data-testid="system-unix">{t('systemUnix')}</ToggleButton>
              <ToggleButton value="windows" data-testid="system-windows">{t('systemWindows')}</ToggleButton>
            </ToggleButtonGroup>
            {!command && <Alert severity="warning">{t('windowsUnavailable')}</Alert>}
            <Box component="ol" sx={{ m: 0, pl: 2.5, '& li': { mb: 1.25 } }}>
              <li>{windows ? t('step1Windows') : t('step1')}</li>
              <li>
                {t('step2')}
                <Stack direction="row" alignItems="center" mt={0.75}
                  data-copy sx={{ bgcolor: 'action.hover', borderRadius: 1, pl: 1.5, pr: 0.5, py: 0.5 }}>
                  <Typography component="code" sx={{ flex: 1, minWidth: 0, fontFamily: 'monospace', fontSize: 14, overflowWrap: 'anywhere' }}>
                    {command ?? '—'}
                  </Typography>
                  <Tooltip title={copied ? t('copied') : t('copy')}>
                    <IconButton size="small" aria-label={t('copy')} disabled={!command} onClick={event => {
                      const box = event.currentTarget.closest('[data-copy]');
                      void copyText(command ?? '').then(ok => {
                      // Not copied (an old browser): the text is selected, for Cmd/Ctrl + C.
                      if (!ok) selectText(box?.querySelector('code') ?? null);
                      setCopied(ok); if (ok) window.setTimeout(() => setCopied(false), 1500);
                    });
                    }}><ContentCopy fontSize="small" /></IconButton>
                  </Tooltip>
                </Stack>
              </li>
              <li>{t('step3')}</li>
            </Box>
            <Typography variant="body2" color="text.secondary">{t('network')}</Typography>
            <Stack direction="row" spacing={1.5} alignItems="center">
              <CircularProgress size={18} />
              <Typography color="text.secondary">{t('waiting')}</Typography>
            </Stack>
            <Typography variant="caption" color="text.secondary">{windows ? t('uninstallWindows') : t('uninstall')}</Typography>
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        {!offer && pairFor ? (
          <Button onClick={onClose}>{t('close')}</Button>
        ) : !offer ? (
          <>
            <Button onClick={onClose}>{t('cancel')}</Button>
            <Button type="submit" variant="contained" disabled={busy || !name.trim()}>{t('next')}</Button>
          </>
        ) : (
          <>
            {!joined && api.newPairingCode && <Button onClick={() => void renew()} disabled={busy} sx={{ mr: 'auto' }}>{t('newCode')}</Button>}
            <Button variant={joined ? 'contained' : 'text'} onClick={onClose}>{t('close')}</Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}

/** On a paired machine's controller page (admins): a new pairing code, e.g. after an install stopped half way. */
export function InstallCard({ online, onOpen }: { online: boolean; onOpen: () => void }) {
  const t = useMessages(messages);
  return (
    <Box sx={{ p: { xs: 2, sm: 3 }, border: 1, borderColor: online ? 'divider' : 'warning.main', borderRadius: 2, bgcolor: 'background.paper' }}>
      <Typography variant="h6" component="h2" mb={0.5}>{t('installCardTitle')}</Typography>
      {!online && <Typography variant="body2" color="text.secondary" mb={1.5}>{t('installCardText')}</Typography>}
      <Button variant={online ? 'outlined' : 'contained'} onClick={onOpen}>{t('installCardButton')}</Button>
    </Box>
  );
}
