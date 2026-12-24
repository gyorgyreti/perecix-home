import CheckCircle from '@mui/icons-material/CheckCircle';
import ComputerOutlined from '@mui/icons-material/ComputerOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import EastOutlined from '@mui/icons-material/EastOutlined';
import ForumOutlined from '@mui/icons-material/ForumOutlined';
import DownloadOutlined from '@mui/icons-material/DownloadOutlined';
import LanguageOutlined from '@mui/icons-material/LanguageOutlined';
import PhoneIphoneOutlined from '@mui/icons-material/PhoneIphoneOutlined';
import { Alert, Box, Button, Card, CardActionArea, Checkbox, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Radio, RadioGroup, Stack, Step, StepLabel, Stepper, Switch, TextField, Tooltip, Typography, useMediaQuery, useTheme } from '@mui/material';
import { useCallback, useEffect, useRef, useState } from 'react';
import { defineMessages, quoted, useI18n, useMessages } from '@george-home/shared-ui';
import type { AiRemote, ApiToken, CentralApi } from '../data/api';

const messages = defineMessages({
  hu: {
    title: 'Saját AI', help: 'A saját AI-od (pl. a Claude app) vezérelheti az otthonodat, a Perecix Home szabályai szerint.',
    connect: 'Új AI-kapcsolat', none: 'Még nincs AI-kapcsolatod.',
    whereHere: 'Csak itthon, ezen a gépen', lastUsed: 'utoljára: {date}', notUsed: 'még nem használta', expires: 'lejár: {date}',
    expired: 'lejárt', revoke: 'Letiltás', revokeConfirm: 'Letiltod a(z) „{name}” kapcsolatot? Az AI azonnal elveszíti a hozzáférést.',
    stepWhere: 'Hol', stepRights: 'Jogok', stepConnect: 'Csatlakoztatás', stepTry: 'Próba',
    where: 'Hol használnád?', here: 'Ezen a gépen', hereHelp: 'A Claude asztali appal (Mac, Windows). Ingyenes, csak itthon, a helyi hálón.',
    phone: 'A telefonomon', phoneHelp: 'A Claude telefonos appjával. Távoli elérés kell hozzá.',
    anywhere: 'Bárhol', anywhereHelp: 'A claude.ai-on, a telefonon és bármelyik gépen. Távoli elérés kell hozzá.',
    whereRemote: 'Telefonon és bárhol', whereRemoteApp: 'Telefonon és bárhol · {app}', whereChat: 'Az asszisztens chatjében · {app}',
    remoteOff: 'Most nem működik: a távoli elérés ki van kapcsolva', remoteDown: 'Most nem működik: nincs kapcsolat a távoli elérés szerveréhez (nincs internet?)',
    nameDefaultPhone: 'Claude (telefon)', nameDefaultAnywhere: 'Claude (bárhol)',
    remoteWhy: 'A telefonon és a weben futó Claude a saját felhőjéből éri el az otthonodat, ezért ehhez távoli elérés kell. Portnyitás nem kell, és a Perecix Home szervere a forgalmat csak továbbítja: titkosítva megy az otthonodig, bele nem lát.',
    remoteUnavailable: 'Ezen a Perecix Home-on nincs távoli elérés.', remoteTurnOn: 'Távoli elérés bekapcsolása',
    remoteAskAdmin: 'A távoli elérést az otthon adminja kapcsolhatja be: kérd meg rá.', remoteCheck: 'Újra megnézem',
    insteadHere: 'Inkább ezen a gépen', remoteNoNet: 'Most nincs kapcsolat a távoli elérés szerveréhez (nincs internet?). Amint visszajön, ez is működik.',
    remoteAddress: 'A Perecix Home címe a Claude-nak:',
    remoteSteps1: 'Nyisd meg a claude.ai-t (böngészőben, akár a telefonon): Beállítások → Csatlakozók → Egyéni csatlakozó hozzáadása.',
    remoteSteps2: 'Név: Perecix Home; cím (URL): a fenti. Hozzáadás.',
    remoteSteps3: 'Kattints a Csatlakozásra: megnyílik a Perecix Home belépése, ott engedélyezd. A jogok a most választottak, ott még módosíthatod őket.',
    remoteSteps4: 'Ugyanazzal a Claude-fiókkal a telefonos appban és a gépeden is ott lesz.',
    pathPhone: 'Telefon', pathClaude: 'Claude', pathRelay: 'Távoli elérés', pathHome: 'Otthon',
    allowedWait: 'Engedélyezve. Várom az első kérést…',
    tipsRemote: 'Még nem jött kérés. Tippek: a csatlakozó a claude.ai-on hozzá van adva és csatlakoztatva; új beszélgetésben kérdezz; a távoli elérés be van kapcsolva.',
    disclaimer: 'Az AI tévedhet. A Perecix Home minden kérését ellenőrzi: amit az admin tiltott, azt elutasítja; amit jóvá kell hagynod, az itt, a Perecix Home-ban vár rád. A védett eszközök mindig kérdeznek.',
    understood: 'Értem', rightsIntro: 'Mit tehet ez a kapcsolat?',
    askAndSwitch: 'Kérdezhet és kapcsolhat', askOnly: 'Csak kérdezhet', camera: 'Láthatja a kameraképeket (ahol az admin engedi)',
    rightsNote: 'Hogy az egyes funkciókkal mit tehet egy AI, azt az admin állítja (Admin → AI-hozzáférés).',
    name: 'A kapcsolat neve', nameDefault: 'Claude (ez a gép)',
    danger: 'Figyelem: a most létrejövő token kulcs az otthonodhoz. Aki megszerzi, 90 napig a nevedben vezérelheti az eszközeidet (a Perecix Home AI-szabályain belül), és ehhez nem kell más, csak a token. Csak a Claude bővítményébe másold be, ne küldd el senkinek, ne tedd ki sehova; ha gyanús, azonnal tiltsd le a kapcsolatot itt. A fiókodhoz érdemes a kétlépcsős belépést is bekapcsolni.',
    dangerOk: 'Értem, vigyázok rá', create: 'Kapcsolat létrehozása',
    token: 'Az AI-token (csak most látszik):', copy: 'Másolás', copied: 'Vágólapra másolva',
    steps1: 'Töltsd le a Perecix Home bővítményt a Claude asztali apphoz.', download: 'Bővítmény letöltése',
    steps2: 'Nyisd meg a letöltött fájlt (george-home.mcpb): a Claude asztali app telepíti.',
    steps3: 'A Claude kéri a Perecix Home címét (ki van töltve) és az AI-tokent: másold be a fentit. A token a gép kulcstartójába kerül.',
    tryIntro: 'Kérdezd meg a Claude-ot:', tryAny: 'Bármilyen kérdés jó, nem csak ez.', waiting: 'Várom az első kérést…',
    connected: 'Megvan: a Claude elérte az otthonodat.',
    tips: 'Még nem jött kérés. Tippek: a Claude asztali app újraindítása; a bővítmény be van kapcsolva (Beállítások → Bővítmények); ez a gép itthon van, ugyanazon a hálón; a cím ugyanaz, amin a Perecix Home-ot most nyitod.',
    tryQuestionNone: 'Milyen eszközeim vannak a Perecix Home-ban?',
    back: 'Vissza', cancel: 'Mégse', next: 'Tovább', done: 'Kész', close: 'Bezárás', failed: 'Nem sikerült: {error}',
    stopMine: 'Vészleállító: minden AI-kapcsolatom leállítása',
  },
  en: {
    title: 'Your own AI', help: 'Your own AI (e.g. the Claude app) can control your home, within Perecix Home’s rules.',
    connect: 'New AI connection', none: 'You have no AI connection yet.',
    whereHere: 'At home only, on this computer', lastUsed: 'last used: {date}', notUsed: 'not used yet', expires: 'expires: {date}',
    expired: 'expired', revoke: 'Disconnect', revokeConfirm: 'Disconnect “{name}”? The AI loses access at once.',
    stepWhere: 'Where', stepRights: 'Rights', stepConnect: 'Connect', stepTry: 'Try',
    where: 'Where would you use it?', here: 'On this computer', hereHelp: 'With the Claude desktop app (Mac, Windows). Free, at home only, on the local network.',
    phone: 'On my phone', phoneHelp: 'With the Claude phone app. It needs remote access.',
    anywhere: 'Anywhere', anywhereHelp: 'On claude.ai, on the phone and on any computer. It needs remote access.',
    whereRemote: 'On the phone and anywhere', whereRemoteApp: 'On the phone and anywhere · {app}', whereChat: 'In the assistant’s chat · {app}',
    remoteOff: 'Not working now: remote access is off', remoteDown: 'Not working now: no connection to the remote access server (no internet?)',
    nameDefaultPhone: 'Claude (phone)', nameDefaultAnywhere: 'Claude (anywhere)',
    remoteWhy: 'Claude on the phone and on the web reaches your home from its own cloud, so this needs remote access. No port needs opening, and Perecix Home’s server only passes the traffic on: it goes encrypted all the way to your home, the server cannot see into it.',
    remoteUnavailable: 'This Perecix Home has no remote access.', remoteTurnOn: 'Turn on remote access',
    remoteAskAdmin: 'Remote access is turned on by the home’s admin: ask them.', remoteCheck: 'Check again',
    insteadHere: 'On this computer instead', remoteNoNet: 'No connection to the remote access server now (no internet?). It works again as soon as it is back.',
    remoteAddress: 'Perecix Home’s address for Claude:',
    remoteSteps1: 'Open claude.ai (in a browser, on the phone too): Settings → Connectors → Add custom connector.',
    remoteSteps2: 'Name: Perecix Home; address (URL): the one above. Add.',
    remoteSteps3: 'Click Connect: Perecix Home’s sign-in opens; allow it there. The rights are the ones chosen now; you can still change them there.',
    remoteSteps4: 'With the same Claude account it is there in the phone app and on your computer too.',
    pathPhone: 'Phone', pathClaude: 'Claude', pathRelay: 'Remote access', pathHome: 'Home',
    allowedWait: 'Allowed. Waiting for the first request…',
    tipsRemote: 'No request yet. Tips: the connector is added and connected on claude.ai; ask in a new chat; remote access is on.',
    disclaimer: 'An AI can be wrong. Perecix Home checks every request: what the admin denied it refuses; what you need to approve waits for you here, in Perecix Home. Protected devices always ask.',
    understood: 'I understand', rightsIntro: 'What may this connection do?',
    askAndSwitch: 'Ask and switch', askOnly: 'Ask only', camera: 'See camera pictures (where the admin allows it)',
    rightsNote: 'What an AI may do with each function the admin sets (Admin → AI access).',
    name: 'The connection’s name', nameDefault: 'Claude (this computer)',
    danger: 'Careful: the token made now is a key to your home. Whoever gets it can control your devices in your name for 90 days (within Perecix Home’s AI rules), with nothing else than the token. Paste it only into the Claude extension; do not send it to anyone or put it anywhere; if anything looks wrong, disconnect it here at once. Turning on the two-step sign-in for your account is worth it too.',
    dangerOk: 'I understand, I will keep it safe', create: 'Create the connection',
    token: 'The AI token (shown only now):', copy: 'Copy', copied: 'Copied to the clipboard',
    steps1: 'Download the Perecix Home extension for the Claude desktop app.', download: 'Download the extension',
    steps2: 'Open the downloaded file (george-home.mcpb): the Claude desktop app installs it.',
    steps3: 'Claude asks for Perecix Home’s address (filled in) and the AI token: paste the one above. The token goes into the computer’s keychain.',
    tryIntro: 'Ask Claude:', tryAny: 'Any question will do, not only this one.', waiting: 'Waiting for the first request…',
    connected: 'Done: Claude reached your home.',
    tips: 'No request yet. Tips: restart the Claude desktop app; the extension is turned on (Settings → Extensions); this computer is at home, on the same network; the address is the one you open Perecix Home on now.',
    tryQuestionNone: 'What devices do I have in Perecix Home?',
    back: 'Back', cancel: 'Cancel', next: 'Next', done: 'Done', close: 'Close', failed: 'It did not work: {error}',
    stopMine: 'Emergency stop: stop all my AI connections',
  },
});

/** The user's own AI: the connections (AI tokens) and the four-step wizard that makes one (Where, Rights, Connect,
 * Try). "On this computer" is the local bridge for Claude Desktop; "On my phone" and "Anywhere" are a connector on
 * claude.ai that signs in to Perecix Home through remote access (OAuth). */
export function AiConnectSection({ api }: { api: CentralApi }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [tokens, setTokens] = useState<ApiToken[]>();
  const [remote, setRemote] = useState<AiRemote>();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const load = useCallback(() => {
    api.listApiTokens?.().then(setTokens, reason => setError(String(reason instanceof Error ? reason.message : reason)));
    api.getAiRemote?.().then(setRemote, () => undefined);
  }, [api]);
  useEffect(load, [load]);
  if (!api.listApiTokens || !api.createApiToken) return null;
  const date = (seconds: number) => new Intl.DateTimeFormat(language === 'hu' ? 'hu-HU' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' })
    .format(new Date(seconds * 1000));
  const connections = (tokens ?? []).filter(token => token.scope === 'ai');
  // A connection signed in from the internet works only while remote access is on and connected.
  const remoteProblem = !remote ? '' : !remote.enabled ? t('remoteOff') : !remote.connected ? t('remoteDown') : '';

  return (
    <Stack gap={1.5}>
      {error && <Alert severity="error">{t('failed', { error })}</Alert>}
      {tokens && !connections.length && <Typography color="text.secondary">{t('none')}</Typography>}
      {connections.map(token => {
        const throughRemote = token.options?.via === 'oauth';
        const inChat = token.options?.via === 'chat';
        return (
          <Stack key={token.id} direction="row" alignItems="center" gap={1.5} data-testid="ai-connection"
            sx={{ border: 1, borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
            {throughRemote ? <PhoneIphoneOutlined color="action" /> : inChat ? <ForumOutlined color="action" /> : <ComputerOutlined color="action" />}
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography fontWeight={500}>{token.name}</Typography>
              <Typography variant="caption" color="text.secondary" component="div">
                {[throughRemote ? (token.options?.app ? t('whereRemoteApp', { app: token.options.app }) : t('whereRemote'))
                  : inChat ? t('whereChat', { app: token.options?.app ?? '' }) : t('whereHere'),
                  token.last_used_at ? t('lastUsed', { date: date(token.last_used_at) }) : t('notUsed'),
                  token.expires_at ? (token.expires_at * 1000 < Date.now() ? t('expired') : t('expires', { date: date(token.expires_at) })) : '']
                  .filter(Boolean).join(' · ')}
              </Typography>
              {throughRemote && remoteProblem && <Typography variant="caption" color="warning.main" component="div" data-testid="ai-connection-problem">{remoteProblem}</Typography>}
            </Box>
            <Button size="small" color="error" onClick={() => {
              if (window.confirm(t('revokeConfirm', { name: token.name }))) void api.revokeApiToken?.(token.id).then(load);
            }}>{t('revoke')}</Button>
          </Stack>
        );
      })}
      <Stack direction="row" gap={1} flexWrap="wrap">
        <Button variant="contained" onClick={() => setOpen(true)} data-testid="ai-connect">{t('connect')}</Button>
        {api.setAiStop && connections.length > 0 && (
          <Button color="error" variant="outlined" onClick={() => void api.setAiStop!(true).catch(reason => setError(String(reason)))}>{t('stopMine')}</Button>
        )}
      </Stack>
      {open && <AiConnectWizard api={api} onClose={() => { setOpen(false); load(); }} />}
    </Stack>
  );
}

type Where = 'here' | 'phone' | 'anywhere';

/** The admin page's remote access tab (AdminPage's ADMIN_REMOTE_ROUTE). */
const ADMIN_REMOTE_ROUTE = '#/admin/remote-access';

function AiConnectWizard({ api, onClose }: { api: CentralApi; onClose: () => void }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const opened = useRef(Date.now() / 1000 - 5);
  const [step, setStep] = useState(0);
  const [where, setWhere] = useState<Where>('here');
  const [understood, setUnderstood] = useState(false);
  const [askOnly, setAskOnly] = useState(false);
  const [camera, setCamera] = useState(false);
  const [name, setName] = useState(t('nameDefault'));
  const [named, setNamed] = useState(false);
  const [careful, setCareful] = useState(false);
  const [made, setMade] = useState<{ token: string; record: ApiToken }>();
  const [remote, setRemote] = useState<AiRemote>();
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [question, setQuestion] = useState('');
  const [allowed, setAllowed] = useState(false);
  const [used, setUsed] = useState(false);
  const [waited, setWaited] = useState(0);
  const throughRemote = where !== 'here';

  function choose(next: Where) {
    setWhere(next);
    if (!named) setName(t(next === 'here' ? 'nameDefault' : next === 'phone' ? 'nameDefaultPhone' : 'nameDefaultAnywhere'));
  }
  const checkRemote = useCallback(() => {
    api.getAiRemote?.().then(setRemote, reason => setError(reason instanceof Error ? reason.message : String(reason)));
  }, [api]);
  // The phone's way: the remote access state, and the wizard's choices kept for the consent page.
  useEffect(() => {
    if (step !== 2 || !throughRemote) return;
    checkRemote();
    void api.prepareAiSignIn?.({ read_only: askOnly, camera, name: name.trim() || t('nameDefaultPhone') }).catch(() => undefined);
  }, [step, throughRemote, checkRemote, api, askOnly, camera, name, t]);
  // The try step's question: from the home's own devices (a thermometer, a lamp), or "what devices do I have?".
  useEffect(() => {
    if (step !== 3) return;
    api.assistSuggestions?.(language === 'en' ? 'en' : 'hu').then(found => {
      const asked = found.suggestions.find(item => item.kind === 'question' && !/^(mit tudsz|what can you do)/.test(item.text));
      setQuestion(asked ? asked.text.charAt(0).toUpperCase() + asked.text.slice(1) + '?' : t('tryQuestionNone'));
    }, () => setQuestion(t('tryQuestionNone')));
  }, [step, api, language, t]);
  // Any first request with the new connection counts (not only the suggested one). Through the phone's way the
  // connection appears when the user allows it on the consent page.
  useEffect(() => {
    if (step !== 3 || used || (!throughRemote && !made)) return;
    const timer = window.setInterval(() => {
      setWaited(seconds => seconds + 3);
      void api.listApiTokens?.().then(list => {
        const mine = throughRemote
          ? list.find(token => token.scope === 'ai' && token.options?.via === 'oauth' && token.created_at >= opened.current)
          : list.find(token => token.id === made?.record.id);
        if (mine) setAllowed(true);
        if (mine?.last_used_at) setUsed(true);
      });
    }, 3000);
    return () => window.clearInterval(timer);
  }, [step, made, used, api, throughRemote]);

  async function create() {
    setBusy(true);
    setError('');
    try {
      setMade(await api.createApiToken!(name.trim() || t('nameDefault'), 'ai',
        { options: { read_only: askOnly, camera } }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  const canNext = step === 0 ? understood : step === 1 ? true : step === 2 ? (throughRemote ? !!remote?.enabled : !!made) : true;
  const places: [Where, string, string, JSX.Element][] = [
    ['here', t('here'), t('hereHelp'), <ComputerOutlined key="h" />],
    ['phone', t('phone'), t('phoneHelp'), <PhoneIphoneOutlined key="p" />],
    ['anywhere', t('anywhere'), t('anywhereHelp'), <LanguageOutlined key="a" />],
  ];
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" fullScreen={phone} aria-label={t('title')}>
      <DialogTitle>{t('title')}</DialogTitle>
      <DialogContent dividers>
        <Stepper activeStep={step} alternativeLabel sx={{ mb: 3 }}>
          {[t('stepWhere'), t('stepRights'), t('stepConnect'), t('stepTry')].map(label => <Step key={label}><StepLabel>{label}</StepLabel></Step>)}
        </Stepper>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {step === 0 && (
          <Stack gap={1.5}>
            <Typography fontWeight={600}>{t('where')}</Typography>
            <RadioGroup value={where} onChange={event => choose(event.target.value as Where)} sx={{ gap: 1 }}>
              {places.map(([value, label, help, icon]) => (
                <Card key={value} variant="outlined" sx={{ borderColor: where === value ? 'primary.main' : 'divider' }}>
                  <CardActionArea sx={{ p: 1.5 }} onClick={() => choose(value)} data-testid={'ai-where-' + value}>
                    <Stack direction="row" gap={1.5} alignItems="center">
                      <Radio checked={where === value} value={value} size="small" inputProps={{ 'aria-label': label }} />
                      <Box sx={{ color: where === value ? 'primary.main' : 'action.active', display: 'flex' }}>{icon}</Box>
                      <Box><Typography fontWeight={600}>{label}</Typography><Typography variant="body2" color="text.secondary">{help}</Typography></Box>
                    </Stack>
                  </CardActionArea>
                </Card>
              ))}
            </RadioGroup>
            <Alert severity="info">{t('disclaimer')}</Alert>
            <FormControlLabel control={<Checkbox checked={understood} onChange={event => setUnderstood(event.target.checked)} />} label={t('understood')} />
          </Stack>
        )}
        {step === 1 && (
          <Stack gap={1.5}>
            <Typography fontWeight={600}>{t('rightsIntro')}</Typography>
            <RadioGroup value={askOnly ? 'ask' : 'switch'} onChange={event => setAskOnly(event.target.value === 'ask')}>
              <FormControlLabel value="switch" control={<Radio />} label={t('askAndSwitch')} />
              <FormControlLabel value="ask" control={<Radio />} label={t('askOnly')} />
            </RadioGroup>
            <FormControlLabel control={<Switch checked={camera} onChange={event => setCamera(event.target.checked)} />} label={t('camera')} />
            <Typography variant="body2" color="text.secondary">{t('rightsNote')}</Typography>
            <TextField size="small" label={t('name')} value={name} onChange={event => { setName(event.target.value); setNamed(true); }} inputProps={{ maxLength: 60 }} />
          </Stack>
        )}
        {step === 2 && !throughRemote && (
          <Stack gap={2}>
            {!made && (
              <Stack gap={1.5}>
                <Alert severity="warning" data-testid="ai-token-warning">{t('danger')}</Alert>
                <FormControlLabel control={<Checkbox checked={careful} onChange={event => setCareful(event.target.checked)} />} label={t('dangerOk')} />
                <Box><Button variant="contained" disabled={busy || !careful} onClick={() => void create()}>{t('create')}</Button></Box>
              </Stack>
            )}
            {made && (
              <>
                <Typography variant="body2">{t('token')}</Typography>
                <Stack direction="row" alignItems="center" gap={1}>
                  <Box component="code" data-testid="ai-token" sx={{ p: 1, bgcolor: 'action.hover', borderRadius: 1, wordBreak: 'break-all', fontSize: 13, flex: 1 }}>{made.token}</Box>
                  <Tooltip title={copied ? t('copied') : t('copy')}>
                    <IconButton aria-label={t('copy')} onClick={() => navigator.clipboard?.writeText(made.token).then(() => setCopied(true), () => undefined)}>
                      <ContentCopyOutlined fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </Stack>
                <Stack component="ol" gap={1.25} sx={{ pl: 2.5, m: 0 }}>
                  <li><Typography variant="body2">{t('steps1')}</Typography>
                    <Button size="small" variant="outlined" startIcon={<DownloadOutlined />} href="/api/ai/bridge.mcpb" download sx={{ mt: 0.75 }}>{t('download')}</Button></li>
                  <li><Typography variant="body2">{t('steps2')}</Typography></li>
                  <li><Typography variant="body2">{t('steps3')}</Typography></li>
                </Stack>
              </>
            )}
          </Stack>
        )}
        {step === 2 && throughRemote && (
          <Stack gap={2} data-testid="ai-remote-connect">
            <Stack direction="row" alignItems="center" gap={0.75} flexWrap="wrap" aria-hidden>
              {[t('pathPhone'), t('pathClaude'), t('pathRelay'), t('pathHome')].map((label, index) => (
                <Stack key={label} direction="row" alignItems="center" gap={0.75}>
                  {index > 0 && <EastOutlined fontSize="small" color="action" />}
                  <Chip size="small" label={label} variant={index === 2 ? 'filled' : 'outlined'} />
                </Stack>
              ))}
            </Stack>
            {!remote && <CircularProgress size={20} />}
            {remote && !remote.enabled && (
              <Stack gap={1.5}>
                <Alert severity="info" data-testid="ai-remote-off">{t('remoteWhy')}</Alert>
                {!remote.available ? <Typography variant="body2">{t('remoteUnavailable')}</Typography>
                  : remote.admin ? <Box><Button variant="contained" href={ADMIN_REMOTE_ROUTE} onClick={onClose}>{t('remoteTurnOn')}</Button></Box>
                  : <Typography variant="body2">{t('remoteAskAdmin')}</Typography>}
                <Stack direction="row" gap={1} flexWrap="wrap">
                  <Button onClick={checkRemote}>{t('remoteCheck')}</Button>
                  <Button onClick={() => { choose('here'); setStep(0); }}>{t('insteadHere')}</Button>
                </Stack>
              </Stack>
            )}
            {remote?.enabled && (
              <>
                <Typography variant="body2" color="text.secondary">{t('remoteWhy')}</Typography>
                {!remote.connected && <Alert severity="warning">{t('remoteNoNet')}</Alert>}
                <Typography variant="body2">{t('remoteAddress')}</Typography>
                <Stack direction="row" alignItems="center" gap={1}>
                  <Box component="code" data-testid="ai-remote-url" sx={{ p: 1, bgcolor: 'action.hover', borderRadius: 1, wordBreak: 'break-all', fontSize: 13, flex: 1 }}>{remote.mcp_url}</Box>
                  <Tooltip title={copied ? t('copied') : t('copy')}>
                    <IconButton aria-label={t('copy')} onClick={() => navigator.clipboard?.writeText(remote.mcp_url ?? '').then(() => setCopied(true), () => undefined)}>
                      <ContentCopyOutlined fontSize="small" />
                    </IconButton>
                  </Tooltip>
                </Stack>
                <Stack component="ol" gap={1.25} sx={{ pl: 2.5, m: 0 }}>
                  {(['remoteSteps1', 'remoteSteps2', 'remoteSteps3', 'remoteSteps4'] as const).map(key => <li key={key}><Typography variant="body2">{t(key)}</Typography></li>)}
                </Stack>
              </>
            )}
          </Stack>
        )}
        {step === 3 && (
          <Stack gap={1.5}>
            <Typography>{t('tryIntro')}</Typography>
            <Typography variant="h6" component="p" data-testid="ai-try-question">{quoted(question, language)}</Typography>
            <Typography variant="body2" color="text.secondary">{t('tryAny')}</Typography>
            {used ? <Alert icon={<CheckCircle />} severity="success" data-testid="ai-connected">{t('connected')}</Alert> : (
              <Stack direction="row" gap={1} alignItems="center"><CircularProgress size={18} /><Typography variant="body2">{allowed && throughRemote ? t('allowedWait') : t('waiting')}</Typography></Stack>
            )}
            {!used && waited >= 120 && <Alert severity="warning">{t(throughRemote ? 'tipsRemote' : 'tips')}</Alert>}
            <Chip size="small" variant="outlined" label={throughRemote ? t('whereRemote') : t('whereHere')} sx={{ alignSelf: 'flex-start' }} />
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        {step < 3 && <Button onClick={onClose}>{t('cancel')}</Button>}
        {step > 0 && step < 3 && <Button onClick={() => setStep(step - 1)}>{t('back')}</Button>}
        <Box sx={{ flex: 1 }} />
        {step < 3 ? <Button variant="contained" disabled={!canNext} onClick={() => setStep(step + 1)}>{t('next')}</Button>
          : <Button variant="contained" onClick={onClose}>{used ? t('done') : t('close')}</Button>}
      </DialogActions>
    </Dialog>
  );
}
