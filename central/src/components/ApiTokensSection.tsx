import { Alert, Box, Button, Chip, IconButton, MenuItem, Stack, TextField, Tooltip, Typography } from '@mui/material';
import CodeOutlined from '@mui/icons-material/CodeOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { defineMessages, useI18n, useMessages } from '@george-home/shared-ui';
import type { ApiToken, CentralApi } from '../data/api';

const messages = defineMessages({
  hu: {
    help: 'Egy külső alkalmazás (telefonos app, szkript, másik vezérlő) ezzel éri el az eszközeidet a nyilvános API-n (/api/v1). Pontosan azt látja és teheti, amit te, de a fiókodat nem módosíthatja.',
    name: 'Megnevezés', namePlaceholder: 'pl. Telefon', scope: 'Jogosultság', scopeRead: 'Csak olvasás',
    scopeControl: 'Olvasás és vezérlés', create: 'Token létrehozása', empty: 'Még nincs tokened.',
    created: 'Létrehozva: {date}', used: 'Utoljára használva: {date}', neverUsed: 'Még nem használták',
    revoke: 'Visszavonás', revokeConfirm: 'Biztosan visszavonod a(z) „{name}” tokent? Az ezt használó alkalmazás azonnal elveszíti a hozzáférést.',
    copy: 'Másolás', copied: 'Vágólapra másolva',
    shownOnce: 'Ez a token csak most látszik: másold ki és tárold biztonságos helyen. Később nem kérhető le újra.',
    usage: 'Használat: Authorization: Bearer <token> fejléc, például GET /api/v1/devices.',
    error: 'Nem sikerült: {error}',
    docs: 'API-leírás és kipróbálás',
  },
  en: {
    help: 'An outside app (a phone app, a script, another controller) reaches your devices with it through the public API (/api/v1). It sees and does exactly what you may, but cannot change your account.',
    name: 'Name', namePlaceholder: 'e.g. Phone', scope: 'Access', scopeRead: 'Read only',
    scopeControl: 'Read and control', create: 'Create token', empty: 'You have no tokens yet.',
    created: 'Created: {date}', used: 'Last used: {date}', neverUsed: 'Not used yet',
    revoke: 'Revoke', revokeConfirm: 'Revoke the token "{name}"? The app using it loses access at once.',
    copy: 'Copy', copied: 'Copied to the clipboard',
    shownOnce: 'This token is shown only now: copy it and keep it somewhere safe. It cannot be shown again.',
    usage: 'Use it as an Authorization: Bearer <token> header, e.g. GET /api/v1/devices.',
    error: 'It did not work: {error}',
    docs: 'API description and trying it out',
  },
});

/** The user's personal API tokens for /api/v1: make, list, revoke (the token itself is shown once). */
export function ApiTokensSection({ api }: { api: CentralApi }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [tokens, setTokens] = useState<ApiToken[]>();
  const [name, setName] = useState('');
  const [scope, setScope] = useState<'read' | 'control'>('read');  // an AI connection is made in "Your own AI"
  const [fresh, setFresh] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.listApiTokens?.().then(list => setTokens(list.filter(token => token.scope !== 'ai')),  // AI connections: in "Your own AI"
      reason => setError(String(reason instanceof Error ? reason.message : reason)));
  }, [api]);
  useEffect(load, [load]);
  if (!api.listApiTokens || !api.createApiToken || !api.revokeApiToken) return null;

  const date = (seconds: number) => new Intl.DateTimeFormat(language === 'hu' ? 'hu-HU' : 'en-GB',
    { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(seconds * 1000));

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const made = await api.createApiToken!(name.trim(), scope);
      setFresh(made.token);
      setCopied(false);
      setName('');
      load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(token: ApiToken) {
    if (!window.confirm(t('revokeConfirm', { name: token.name }))) return;
    try {
      await api.revokeApiToken!(token.id);
      load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }

  return (
    <Stack gap={2}>
      <Typography variant="body2">{t('help')}</Typography>
      <Box><Button size="small" variant="outlined" href="#/api" startIcon={<CodeOutlined />}>{t('docs')}</Button></Box>
      {fresh && (
        <Alert severity="warning" onClose={() => setFresh(null)}>
          <Typography variant="body2" mb={1}>{t('shownOnce')}</Typography>
          <Stack direction="row" alignItems="center" gap={1}>
            <Box component="code" sx={{ p: 1, bgcolor: 'background.paper', borderRadius: 1, wordBreak: 'break-all', fontSize: 13 }}>
              {fresh}
            </Box>
            <Tooltip title={copied ? t('copied') : t('copy')}>
              <IconButton aria-label={t('copy')}
                onClick={() => navigator.clipboard?.writeText(fresh).then(() => setCopied(true), () => undefined)}>
                <ContentCopyOutlined fontSize="small" />
              </IconButton>
            </Tooltip>
          </Stack>
          <Typography variant="caption" display="block" mt={1}>{t('usage')}</Typography>
        </Alert>
      )}
      {error && <Alert severity="error">{t('error', { error })}</Alert>}
      <Stack component="form" onSubmit={create} direction={{ xs: 'column', sm: 'row' }} gap={1.5} alignItems={{ sm: 'center' }}>
        <TextField size="small" label={t('name')} placeholder={t('namePlaceholder')} value={name}
          onChange={event => setName(event.target.value)} inputProps={{ maxLength: 60 }} sx={{ flex: 1 }} />
        <TextField select size="small" label={t('scope')} value={scope} sx={{ minWidth: 200 }}
          onChange={event => setScope(event.target.value as 'read' | 'control')}>
          <MenuItem value="read">{t('scopeRead')}</MenuItem>
          <MenuItem value="control">{t('scopeControl')}</MenuItem>
        </TextField>
        <Button type="submit" variant="outlined" disabled={busy || !name.trim()}>{t('create')}</Button>
      </Stack>
      {tokens && tokens.length === 0 && <Typography color="text.secondary">{t('empty')}</Typography>}
      {tokens && tokens.length > 0 && (
        <Stack component="ul" gap={1} sx={{ listStyle: 'none', m: 0, p: 0 }}>
          {tokens.map(token => (
            <Stack component="li" key={token.id} direction="row" alignItems="center" gap={1.5}
              sx={{ border: 1, borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
                  <Typography fontWeight={500}>{token.name}</Typography>
                  <Chip size="small" variant="outlined" label={token.scope === 'control' ? t('scopeControl') : t('scopeRead')} />
                  <Typography variant="body2" color="text.secondary">…{token.hint}</Typography>
                </Stack>
                <Typography variant="caption" color="text.secondary">
                  {t('created', { date: date(token.created_at) })} · {token.last_used_at ? t('used', { date: date(token.last_used_at) }) : t('neverUsed')}
                </Typography>
              </Box>
              <Button size="small" color="error" startIcon={<DeleteOutline />} onClick={() => revoke(token)}>{t('revoke')}</Button>
            </Stack>
          ))}
        </Stack>
      )}
    </Stack>
  );
}
