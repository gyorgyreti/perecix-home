import { Alert, Box, Button, CircularProgress, LinearProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControl, FormControlLabel, InputLabel, Link, MenuItem, Radio, RadioGroup, Select, Stack, Switch, TextField, Typography, useMediaQuery, useTheme } from '@mui/material';
import HelpOutline from '@mui/icons-material/HelpOutline';
import { useEffect, useState } from 'react';
import { ApiError, defineMessages, useMessages } from '@george-home/shared-ui';
import type { AiChatInput, AiChatMode, AiChatSettings, CentralApi } from '../data/api';
import { AiKeyGuide } from './AiKeyGuide';

const messages = defineMessages({
  hu: {
    title: 'Saját AI a chatben',
    intro: 'A saját AI-od (saját kulccsal vagy a hálózatodon futó modellel) válaszolhat itt, az asszisztens helyett vagy mellett. A Perecix Home ugyanazokkal a szabályokkal engedi, mint a Claude appot.',
    provider: 'Melyik AI?', key: 'API-kulcs', keyKept: 'API-kulcs (mentve: …{hint}; üresen hagyva marad)',
    keyHelp: 'A szolgáltatónál kapod; a Perecix Home titkosítva őrzi, és nem mutatja meg újra.', keyHow: 'Hogyan kapok kulcsot?',
    keyCopilot: 'GitHub-token (github_pat_…)', keyCopilotHelp: 'A saját GitHub-fiókod tokenje „Copilot Requests” joggal; a Perecix Home titkosítva őrzi. A használat a Copilot-előfizetésed keretéből fogy.',
    runtimeMissing: 'A Copilot a központon van; a mentéskor egyszer kicsomagolódik.', runtimeStart: 'Előkészítés most',
    runtimePluginOff: 'A GitHub Copilot bővítmény nincs bekapcsolva. Egy admin kapcsolhatja be: Admin → Bővítmények.',
    runtimeInstalling: 'A GitHub Copilot bővítmény most kerül fel a központra; utána itt használható.',
    runtimePreparing: 'A Copilot előkészítése a központon…', runtimeFailed: 'A Copilot előkészítése nem sikerült.', runtimeRetry: 'Újra',
    runtimeUnsupported: 'Ezen a központon a Copilot nem futhat (a gép típusa vagy egy hiányzó csomag miatt). A többi szolgáltató működik.',
    address: 'A modell címe a hálózaton', addressHelp: 'Pl. http://192.168.0.20:11434/v1 (a központ gépéről elérhetően).',
    model: 'Modell', check: 'Kapcsolat ellenőrzése', checked: 'Rendben: {count} modell elérhető.',
    mode: 'Mikor kapja az AI az üzeneteket?', modeFallback: 'Csak ha az asszisztens nem érti', modeAll: 'Minden üzenetet', modeOff: 'Most ki',
    rights: 'Mit tehet?', askAndSwitch: 'Kérdezhet és kapcsolhat', askOnly: 'Csak kérdezhet',
    camera: 'Láthatja a kameraképeket (ahol az admin engedi; csak a Claude)', name: 'A kapcsolat neve', nameDefault: '{app} a chatben',
    outgoing: 'Amit az AI kap, a szolgáltatójához megy: a kérdésed, az eszközeid neve és állapota, és amit a kérdéshez megnéz. A helyi modell a hálózatodon marad. A használatot a szolgáltató a te kulcsodra számolja.',
    claudeApp: 'A Claude appot használnád inkább (telefonon, gépen)?', claudeAppLink: 'Saját AI csatlakoztatása',
    save: 'Mentés', remove: 'AI kikapcsolása és a kulcs törlése', cancel: 'Mégse', failed: 'Nem sikerült: {error}',
    errors_ai_key_invalid: 'A kulcsot a szolgáltató nem fogadta el.', errors_ai_unreachable: 'A címen nem érem el a modellt.',
    errors_ai_model_unknown: 'Ezt a modellt a szolgáltató nem ismeri.', errors_ai_busy: 'A szolgáltató most túlterhelt.',
    errors_ai_key_workspace: 'Ez a kulcs a teljes szervezetre szól: kérj egy munkaterületre (pl. Default) szóló kulcsot (lásd: Hogyan kapok kulcsot?).',
    errors_ai_key_classic: 'Ez klasszikus GitHub-token (ghp_…): a Copilothoz fine-grained token kell (github_pat_…), lásd: Hogyan kapok kulcsot?',
    errors_ai_preparing: 'A Copilot még készül a központon: kicsit később próbáld újra.', errors_ai_plugin_off: 'A GitHub Copilot bővítmény nincs bekapcsolva (Admin → Bővítmények).', errors_ai_unsupported_machine: 'Ezen a központon a Copilot nem futhat.',
    errors_ai_no_subscription: 'Ehhez a GitHub-fiókhoz nincs Copilot-előfizetés (vagy a tokennek nincs „Copilot Requests” joga).',
    errors_ai_runtime_failed: 'A Copilot előkészítése nem sikerült.',
  },
  en: {
    title: 'Your own AI in the chat',
    intro: 'Your own AI (with your own key, or a model running on your network) can answer here, instead of or beside the assistant. Perecix Home lets it act under the same rules as the Claude app.',
    provider: 'Which AI?', key: 'API key', keyKept: 'API key (saved: …{hint}; left empty it stays)',
    keyHelp: 'You get it from the provider; Perecix Home keeps it encrypted and never shows it again.', keyHow: 'How do I get a key?',
    keyCopilot: 'GitHub token (github_pat_…)', keyCopilotHelp: 'A token of your own GitHub account with the “Copilot Requests” permission; Perecix Home keeps it encrypted. The use counts against your Copilot plan.',
    runtimeMissing: 'Copilot is on the central; it is unpacked once when you save.', runtimeStart: 'Prepare now',
    runtimePluginOff: 'The GitHub Copilot plugin is not turned on. An admin can turn it on: Admin → Plugins.',
    runtimeInstalling: 'The GitHub Copilot plugin is being installed on the central; it can be used here afterwards.',
    runtimePreparing: 'Preparing Copilot on the central…', runtimeFailed: 'Copilot could not be prepared.', runtimeRetry: 'Retry',
    runtimeUnsupported: 'Copilot cannot run on this central (its machine type or a missing package). The other providers work.',
    address: 'The model’s address on the network', addressHelp: 'E.g. http://192.168.0.20:11434/v1 (reachable from the central’s machine).',
    model: 'Model', check: 'Check the connection', checked: 'All right: {count} models available.',
    mode: 'When does the AI get the messages?', modeFallback: 'Only when the assistant does not understand', modeAll: 'Every message', modeOff: 'Off for now',
    rights: 'What may it do?', askAndSwitch: 'Ask and switch', askOnly: 'Ask only',
    camera: 'See camera pictures (where the admin allows it; Claude only)', name: 'The connection’s name', nameDefault: '{app} in the chat',
    outgoing: 'What the AI gets goes to its provider: your question, your devices’ names and states, and what it looks at for the question. A local model stays on your network. The provider bills the use to your key.',
    claudeApp: 'Would you rather use the Claude app (phone, computer)?', claudeAppLink: 'Connect your own AI',
    save: 'Save', remove: 'Turn the AI off and delete the key', cancel: 'Cancel', failed: 'It did not work: {error}',
    errors_ai_key_invalid: 'The provider did not accept the key.', errors_ai_unreachable: 'The model cannot be reached at that address.',
    errors_ai_model_unknown: 'The provider does not know this model.', errors_ai_busy: 'The provider is overloaded right now.',
    errors_ai_key_workspace: 'This key is for the whole organization: make one for a workspace (e.g. Default) (see: How do I get a key?).',
    errors_ai_key_classic: 'This is a classic GitHub token (ghp_…): Copilot needs a fine-grained one (github_pat_…), see: How do I get a key?',
    errors_ai_preparing: 'Copilot is still being prepared on the central: try again a little later.', errors_ai_plugin_off: 'The GitHub Copilot plugin is not turned on (Admin → Plugins).', errors_ai_unsupported_machine: 'Copilot cannot run on this central.',
    errors_ai_no_subscription: 'This GitHub account has no Copilot plan (or the token lacks the “Copilot Requests” permission).',
    errors_ai_runtime_failed: 'Copilot could not be prepared.',
  },
});

const PROVIDER_ORDER = ['copilot', 'anthropic', 'openai', 'gemini', 'ollama', 'lmstudio'];
const DEFAULT_PROVIDER = 'copilot';

/** The user's own AI for the assistant's chat: provider, key or local address, model, mode, rights. */
/** A provider's first model: its own list's first, "auto" for Copilot (it chooses), else none yet. */
function defaultModel(settings: AiChatSettings, provider: string) {
  return provider === 'copilot' ? 'auto' : settings.providers[provider]?.models[0] ?? '';
}

export function AiChatSetup({ api, onClose, onSaved }: { api: CentralApi; onClose: () => void; onSaved: (settings: AiChatSettings) => void }) {
  const t = useMessages(messages);
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const [current, setCurrent] = useState<AiChatSettings>();
  const [provider, setProvider] = useState(DEFAULT_PROVIDER);
  const [key, setKey] = useState('');
  const [address, setAddress] = useState('');
  const [model, setModel] = useState('');
  const [models, setModels] = useState<string[]>([]);
  const [mode, setMode] = useState<AiChatMode>('fallback');
  const [askOnly, setAskOnly] = useState(false);
  const [camera, setCamera] = useState(false);
  const [name, setName] = useState('');
  const [named, setNamed] = useState(false);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [guide, setGuide] = useState(false);

  useEffect(() => {
    api.getAiChat?.().then(found => {
      setCurrent(found);
      const chosen = found.provider ?? DEFAULT_PROVIDER;
      setProvider(chosen);
      setModel(found.model ?? defaultModel(found, chosen));
      setAddress(found.base_url ?? found.providers[chosen]?.base_url ?? '');
      setMode(found.configured ? found.mode : 'fallback');
      setAskOnly(found.read_only);
      setCamera(found.camera);
      if (found.connection_name) { setName(found.connection_name); setNamed(true); }
    }, reason => setError(reason instanceof Error ? reason.message : String(reason)));
  }, [api]);

  const spec = current?.providers[provider];
  const isCopilot = provider === 'copilot';
  const runtime = current?.copilot;
  // While the Copilot plugin comes to the central or is unpacked there: its state, asked again now and then.
  useEffect(() => {
    if (!isCopilot || (runtime?.state !== 'preparing' && runtime?.state !== 'installing')) return;
    const timer = window.setTimeout(() => { api.getAiChat?.().then(setCurrent, () => undefined); }, 2000);
    return () => window.clearTimeout(timer);
  }, [api, isCopilot, runtime]);
  const label = spec?.label ?? '';
  useEffect(() => { if (!named && label) setName(t('nameDefault', { app: label })); }, [label, named, t]);

  function choose(next: string) {
    setProvider(next);
    setModels([]);
    setNote('');
    setKey('');
    setModel(next === current?.provider ? current?.model ?? '' : current ? defaultModel(current, next) : '');
    setAddress(next === current?.provider && current?.base_url ? current.base_url : current?.providers[next]?.base_url ?? '');
  }

  const input = (): AiChatInput => ({ provider, model: model.trim(), ...(key.trim() ? { api_key: key.trim() } : {}),
    ...(spec?.local ? { base_url: address.trim() } : {}), mode, read_only: askOnly, camera, name: name.trim() });
  const explain = (reason: unknown) => {
    const code = reason instanceof ApiError ? reason.code : undefined;
    const known = code && (['ai_key_invalid', 'ai_unreachable', 'ai_model_unknown', 'ai_busy', 'ai_key_workspace', 'ai_key_classic',
      'ai_preparing', 'ai_plugin_off', 'ai_unsupported_machine', 'ai_no_subscription', 'ai_runtime_failed'] as const).find(item => item === code);
    if (code === 'ai_preparing') void api.getAiChat?.().then(setCurrent, () => undefined);
    return known ? t(`errors_${known}`) : t('failed', { error: reason instanceof Error ? reason.message : String(reason) });
  };

  async function check() {
    setBusy(true); setError(''); setNote('');
    try {
      const found = await api.checkAiChat!({ ...input(), model: model.trim() || 'x' });
      setModels(isCopilot ? ['auto', ...found.models.filter(item => item !== 'auto')] : found.models);
      if (!model.trim() && found.models.length) setModel(found.models[0]);
      setNote(t('checked', { count: found.models.length }));
    } catch (reason) { setError(explain(reason)); } finally { setBusy(false); }
  }

  async function save() {
    setBusy(true); setError('');
    try { onSaved(await api.saveAiChat!(input())); } catch (reason) { setError(explain(reason)); } finally { setBusy(false); }
  }

  async function prepare() {
    setError('');
    try { await api.prepareCopilot?.(); setCurrent(await api.getAiChat!()); } catch (reason) { setError(explain(reason)); }
  }

  async function remove() {
    setBusy(true);
    try { await api.removeAiChat!(); onSaved({ ...current!, configured: false, connected: false, mode: 'off' }); }
    catch (reason) { setError(explain(reason)); } finally { setBusy(false); }
  }

  const keyMissing = !!spec?.key && !key.trim() && !(current?.provider === provider && current?.key_hint);
  const choices = spec?.models.length ? spec.models : models;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" fullScreen={phone} aria-label={t('title')}>
      <DialogTitle>{t('title')}</DialogTitle>
      <DialogContent dividers>
        {!current ? <CircularProgress /> : (
          <Stack gap={2} data-testid="ai-chat-setup">
            <Typography variant="body2" color="text.secondary">{t('intro')}</Typography>
            {error && <Alert severity="error">{error}</Alert>}
            <FormControl size="small">
              <InputLabel id="ai-chat-provider">{t('provider')}</InputLabel>
              <Select labelId="ai-chat-provider" label={t('provider')} value={provider} onChange={event => choose(event.target.value)}
                data-testid="ai-chat-provider">
                {PROVIDER_ORDER.filter(item => current.providers[item]).map(item => (
                  <MenuItem key={item} value={item}>{current.providers[item].label}</MenuItem>))}
              </Select>
            </FormControl>
            {spec?.key && (
              <Stack gap={0.5}>
                <TextField size="small" type="password" autoComplete="off" value={key} onChange={event => setKey(event.target.value)}
                  label={current.provider === provider && current.key_hint ? t('keyKept', { hint: current.key_hint }) : isCopilot ? t('keyCopilot') : t('key')}
                  helperText={isCopilot ? t('keyCopilotHelp') : t('keyHelp')} inputProps={{ maxLength: 300, 'data-testid': 'ai-chat-key' }} />
                <Button size="small" startIcon={<HelpOutline fontSize="small" />} onClick={() => setGuide(true)}
                  sx={{ alignSelf: 'flex-start' }} data-testid="ai-key-how">{t('keyHow')}</Button>
              </Stack>
            )}
            {isCopilot && runtime && runtime.state !== 'ready' && (
              <Box data-testid="ai-copilot-runtime">
                {runtime.state === 'unsupported' ? <Alert severity="warning">{t('runtimeUnsupported')}</Alert>
                  : runtime.state === 'plugin_off' ? <Alert severity="info">{t('runtimePluginOff')}</Alert>
                  : runtime.state === 'preparing' || runtime.state === 'installing' ? (
                    <Stack gap={0.75}>
                      <Typography variant="body2">{t(runtime.state === 'installing' ? 'runtimeInstalling' : 'runtimePreparing')}</Typography>
                      <LinearProgress variant="indeterminate" />
                    </Stack>
                  ) : runtime.state === 'failed' ? (
                    <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => void prepare()}>{t('runtimeRetry')}</Button>}>
                      {t('runtimeFailed')}</Alert>
                  ) : <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => void prepare()}>{t('runtimeStart')}</Button>}>
                    {t('runtimeMissing')}</Alert>}
              </Box>
            )}
            {spec?.local && (
              <TextField size="small" value={address} onChange={event => setAddress(event.target.value)} label={t('address')}
                helperText={t('addressHelp')} inputProps={{ maxLength: 200, 'data-testid': 'ai-chat-address' }} />
            )}
            <Stack direction="row" gap={1} alignItems="flex-start">
              {spec?.models.length ? (
                <FormControl size="small" sx={{ flex: 1 }}>
                  <InputLabel id="ai-chat-model">{t('model')}</InputLabel>
                  <Select labelId="ai-chat-model" label={t('model')} value={model} onChange={event => setModel(event.target.value)}>
                    {choices.map(item => <MenuItem key={item} value={item}>{item}</MenuItem>)}
                  </Select>
                </FormControl>
              ) : (
                <TextField size="small" sx={{ flex: 1 }} label={t('model')} value={model} onChange={event => setModel(event.target.value)}
                  select={models.length > 0} inputProps={{ maxLength: 100, 'data-testid': 'ai-chat-model' }}>
                  {models.map(item => <MenuItem key={item} value={item}>{item}</MenuItem>)}
                </TextField>
              )}
              <Button variant="outlined" disabled={busy || keyMissing} onClick={() => void check()} sx={{ whiteSpace: 'nowrap' }}>{t('check')}</Button>
            </Stack>
            {note && <Alert severity="success">{note}</Alert>}
            <Box>
              <Typography fontWeight={600}>{t('mode')}</Typography>
              <RadioGroup value={mode} onChange={event => setMode(event.target.value as AiChatMode)}>
                <FormControlLabel value="fallback" control={<Radio />} label={t('modeFallback')} />
                <FormControlLabel value="all" control={<Radio />} label={t('modeAll')} />
                <FormControlLabel value="off" control={<Radio />} label={t('modeOff')} />
              </RadioGroup>
            </Box>
            <Box>
              <Typography fontWeight={600}>{t('rights')}</Typography>
              <RadioGroup value={askOnly ? 'ask' : 'switch'} onChange={event => setAskOnly(event.target.value === 'ask')}>
                <FormControlLabel value="switch" control={<Radio />} label={t('askAndSwitch')} />
                <FormControlLabel value="ask" control={<Radio />} label={t('askOnly')} />
              </RadioGroup>
              <FormControlLabel control={<Switch checked={camera} onChange={event => setCamera(event.target.checked)} />} label={t('camera')} />
            </Box>
            <TextField size="small" label={t('name')} value={name} onChange={event => { setName(event.target.value); setNamed(true); }} inputProps={{ maxLength: 60 }} />
            <Alert severity="info" data-testid="ai-chat-outgoing">{t('outgoing')}</Alert>
            <Typography variant="body2">{t('claudeApp')} <Link href="#/beallitasok" onClick={onClose}>{t('claudeAppLink')}</Link></Typography>
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        {current?.configured && <Button color="error" disabled={busy} onClick={() => void remove()}>{t('remove')}</Button>}
        <Box sx={{ flex: 1 }} />
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button variant="contained" disabled={busy || !current || keyMissing || !model.trim() || !name.trim()} onClick={() => void save()}
          data-testid="ai-chat-save">{t('save')}</Button>
      </DialogActions>
      {guide && <AiKeyGuide provider={provider} label={label} onClose={() => setGuide(false)} />}
    </Dialog>
  );
}
