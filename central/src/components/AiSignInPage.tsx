import LockOutlined from '@mui/icons-material/LockOutlined';
import { Alert, Box, Button, CircularProgress, FormControlLabel, Paper, Radio, RadioGroup, Stack, Switch, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { defineMessages, useMessages } from '@george-home/shared-ui';
import type { AiSignInRequest, CentralApi } from '../data/api';

const messages = defineMessages({
  hu: {
    title: '„{app}” hozzáférést kér az otthonodhoz',
    known: 'Ismert AI-app; a belépés után ide tér vissza: {host}.',
    local: 'Egy program ezen a gépen kér hozzáférést (pl. a Claude Code). Csak akkor engedélyezd, ha te indítottad most.',
    rights: 'Mit tehet?', askAndSwitch: 'Kérdezhet és kapcsolhat', askOnly: 'Csak kérdezhet',
    camera: 'Láthatja a kameraképeket (ahol az admin engedi)', name: 'A kapcsolat neve',
    rules: 'Hogy az egyes funkciókkal mit tehet egy AI, azt az admin állítja; amit jóvá kell hagynod, az a Perecix Home-ban vár rád, a védett eszközök mindig kérdeznek. Az AI tévedhet.',
    warning: 'Engedélyezés után a(z) {app} a nevedben vezérelheti az otthonodat (a fenti jogokkal és a Perecix Home AI-szabályain belül). A kapcsolat 90 napig érvényes, használat közben meghosszabbodik; bármikor letilthatod: Beállítások → Saját AI. Az eszközeid nevei és állapota az AI szolgáltatójához kerülnek.',
    allow: 'Engedélyezem', deny: 'Nem engedem', gone: 'Ez a belépési kérés lejárt vagy már megválaszolták. Kezdd újra a Claude-ban (Csatlakozás).',
    back: 'Vissza a Perecix Home-ba', remoteName: '{app} (telefon és web)', failed: 'Nem sikerült: {error}', going: 'Visszairányítás a(z) {app} felé…',
  },
  en: {
    title: '“{app}” asks for access to your home',
    known: 'A known AI app; after signing in it returns to: {host}.',
    local: 'A program on this computer asks for access (e.g. Claude Code). Allow it only if you started it just now.',
    rights: 'What may it do?', askAndSwitch: 'Ask and switch', askOnly: 'Ask only',
    camera: 'See camera pictures (where the admin allows it)', name: 'The connection’s name',
    rules: 'What an AI may do with each function the admin sets; what you need to approve waits for you in Perecix Home, and protected devices always ask. An AI can be wrong.',
    warning: 'Once allowed, {app} can control your home in your name (with the rights above and within Perecix Home’s AI rules). The connection lasts 90 days and is extended while used; you can disconnect it any time: Settings → Your own AI. Your devices’ names and states go to the AI’s provider.',
    allow: 'Allow', deny: 'Do not allow', gone: 'This sign-in request expired or was answered. Start again in Claude (Connect).',
    back: 'Back to Perecix Home', remoteName: '{app} (phone and web)', failed: 'It did not work: {error}', going: 'Taking you back to {app}…',
  },
});

/** An AI app's sign-in (OAuth, server/ai_oauth.py): the user, signed in to Perecix Home, sees which app asks, where it
 * returns and the rights, and allows it (the browser goes back to the app with a one-time code) or not. */
export function AiSignInPage({ api, id, onBack }: { api: CentralApi; id: string; onBack: () => void }) {
  const t = useMessages(messages);
  const [request, setRequest] = useState<AiSignInRequest | null>();
  const [askOnly, setAskOnly] = useState(false);
  const [camera, setCamera] = useState(false);
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [going, setGoing] = useState(false);

  useEffect(() => {
    api.getAiSignIn?.(id).then(found => {
      setRequest(found);
      setAskOnly(found.read_only);
      setCamera(found.camera);
      setName(found.name ?? (found.local ? found.app : t('remoteName', { app: found.app })));
    }, () => setRequest(null));
  }, [api, id, t]);

  async function decide(allow: boolean) {
    setError('');
    setGoing(true);
    try {
      const answer = await api.decideAiSignIn!(id, allow ? { allow, read_only: askOnly, camera, name: name.trim() } : { allow });
      window.location.assign(answer.redirect);
    } catch (reason) {
      setGoing(false);
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  return (
    <Box sx={{ display: 'flex', justifyContent: 'center', py: { xs: 2, sm: 4 } }}>
      <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 }, maxWidth: 560, width: '100%' }} data-testid="ai-sign-in">
        {request === undefined && <CircularProgress />}
        {request === null && (
          <Stack gap={2}>
            <Alert severity="warning">{t('gone')}</Alert>
            <Box><Button onClick={onBack}>{t('back')}</Button></Box>
          </Stack>
        )}
        {request && (
          <Stack gap={2}>
            <Stack direction="row" gap={1.5} alignItems="center">
              <LockOutlined color="primary" />
              <Typography variant="h6" component="h1">{t('title', { app: request.app })}</Typography>
            </Stack>
            {request.local ? <Alert severity="warning">{t('local')}</Alert>
              : <Typography variant="body2" color="text.secondary">{t('known', { host: request.returns_to })}</Typography>}
            {error && <Alert severity="error">{t('failed', { error })}</Alert>}
            <Typography fontWeight={600}>{t('rights')}</Typography>
            <RadioGroup value={askOnly ? 'ask' : 'switch'} onChange={event => setAskOnly(event.target.value === 'ask')}>
              <FormControlLabel value="switch" control={<Radio />} label={t('askAndSwitch')} />
              <FormControlLabel value="ask" control={<Radio />} label={t('askOnly')} />
            </RadioGroup>
            <FormControlLabel control={<Switch checked={camera} onChange={event => setCamera(event.target.checked)} />} label={t('camera')} />
            <TextField size="small" label={t('name')} value={name} onChange={event => setName(event.target.value)} inputProps={{ maxLength: 60 }} />
            <Typography variant="body2" color="text.secondary">{t('rules')}</Typography>
            <Alert severity="warning">{t('warning', { app: request.app })}</Alert>
            {going ? <Typography variant="body2">{t('going', { app: request.app })}</Typography> : (
              <Stack direction="row" gap={1} justifyContent="flex-end">
                <Button onClick={() => void decide(false)}>{t('deny')}</Button>
                <Button variant="contained" disabled={!name.trim()} onClick={() => void decide(true)} data-testid="ai-sign-in-allow">{t('allow')}</Button>
              </Stack>
            )}
          </Stack>
        )}
      </Paper>
    </Box>
  );
}
