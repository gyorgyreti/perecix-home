/**
 * The API page (#/api, #/api/<API device id>): the public API's description, read and tried out in Scalar
 * (public/api-docs.html in a frame, so its own address handling and styles stay apart from the app's). The whole
 * API or one device's own description, chosen here; requests run with the signed-in session.
 */
import { Alert, Autocomplete, Box, Button, Card, IconButton, Stack, TextField, Typography } from '@mui/material';
import { useColorScheme } from '@mui/material/styles';
import ArrowBack from '@mui/icons-material/ArrowBack';
import CodeOutlined from '@mui/icons-material/CodeOutlined';
import KeyOutlined from '@mui/icons-material/KeyOutlined';
import OpenInNew from '@mui/icons-material/OpenInNew';
import { useMemo } from 'react';
import { defineMessages, Panel, useMessages } from '@george-home/shared-ui';

export const API_ROUTE = '#/api';

/** "#/api" (the whole API) or "#/api/<API device id>"; undefined for any other address. */
export function readApiRoute(hash: string): { device?: string } | undefined {
  if (hash === API_ROUTE) return {};
  const match = /^#\/api\/([^/]+)$/.exec(hash);
  return match ? { device: decodeURIComponent(match[1]) } : undefined;
}

/** A device's id in the API: a real device's own id (d-…), a simulated one's "<controller>--<id>" (api_v1.device_id). */
export function apiDeviceId(target: string, deviceId: string) {
  return deviceId.startsWith('d-') ? deviceId : `${target}--${deviceId}`;
}

export interface ApiDeviceOption {
  id: string;
  name: string;
  location: string;
}

const messages = defineMessages({
  hu: {
    title: 'API',
    back: 'Vissza',
    intro: 'A Perecix Home nyilvános API-ja (/api/v1): az eszközeid lekérdezése és vezérlése más alkalmazásból, szkriptből. A leírás a kódból készül, és itt ki is próbálhatod („Test Request”).',
    scope: 'Leírás',
    whole: 'A teljes API',
    deviceHint: 'Egy eszköz saját leírása: pontosan azok a funkciók, amelyeket az az eszköz tud, kipróbálható példákkal.',
    tokens: 'API-tokenek',
    newTab: 'Megnyitás új lapon',
    tryNote: 'A kipróbálás a bejelentkezett fiókoddal, valódi kéréssel fut: valódi eszközt is kapcsolhat (a példák az eszköz mostani értékeit küldik, így amíg nem írod át őket, nem változik semmi). Védett eszközt az API sem kapcsol.',
    tokenNote: 'Más alkalmazásból API-tokennel: Authorization: Bearer <token> fejléc. Tokent a beállításokban hozhatsz létre.',
    lanNote: 'Ezt az oldalt titkosítatlan kapcsolaton nyitottad meg: a helyi hálózaton a token és a kérések nyíltan haladnak. Kívülről a távoli elérést (HTTPS) használd.',
    frame: 'API-leírás',
    noDevice: 'Nincs ilyen eszköz',
  },
  en: {
    title: 'API',
    back: 'Back',
    intro: 'Perecix Home\'s public API (/api/v1): read and control your devices from another app or a script. The description is made from the code, and you can try it out here ("Test Request").',
    scope: 'Description',
    whole: 'The whole API',
    deviceHint: 'One device\'s own description: exactly what that device can do, with examples to try.',
    tokens: 'API tokens',
    newTab: 'Open in a new tab',
    tryNote: 'Trying it out runs a real request with your signed-in account: it may switch a real device (the examples send the device\'s current values, so nothing changes until you edit them). The API does not switch a protected device either.',
    tokenNote: 'From another app, with an API token: an Authorization: Bearer <token> header. Tokens are made in the settings.',
    lanNote: 'This page was opened over an unencrypted connection: on the home network the token and the requests travel in the clear. From outside, use the remote access (HTTPS).',
    frame: 'API description',
    noDevice: 'No such device',
  },
});

export function ApiDocsPage({ device, devices, onBack, onNavigate, onTokens }: {
  /** The API id of the device whose description is shown; none: the whole API. */
  device?: string;
  devices: ApiDeviceOption[];
  onBack: () => void;
  onNavigate: (hash: string) => void;
  onTokens: () => void;
}) {
  const t = useMessages(messages);
  const { mode, systemMode } = useColorScheme();
  const dark = (mode === 'system' ? systemMode : mode ?? 'dark') !== 'light';
  const source = `/api-docs.html?theme=${dark ? 'dark' : 'light'}${device ? `&device=${encodeURIComponent(device)}` : ''}`;
  const unencrypted = location.protocol === 'http:' && !['127.0.0.1', 'localhost'].includes(location.hostname);
  // The app refreshes its state every few seconds: the options stay the same objects until a device really changes,
  // else the open list would jump back to its top at each refresh.
  const signature = JSON.stringify(devices);
  const wholeName = t('whole');
  const options = useMemo(() => [{ id: '', name: wholeName, location: '' }, ...JSON.parse(signature) as ApiDeviceOption[]],
    [signature, wholeName]);
  const wholeOption = options[0];
  const chosen = device ? options.find(item => item.id === device) : undefined;

  return (
    <Stack spacing={2.5} data-testid="api-page">
      <Stack direction="row" alignItems="center" gap={1.5}>
        <IconButton aria-label={t('back')} onClick={onBack}><ArrowBack /></IconButton>
        <Typography variant="h5" component="h1" sx={{ flex: 1 }}>{t('title')}</Typography>
        <Button startIcon={<KeyOutlined />} onClick={onTokens}>{t('tokens')}</Button>
        <Button startIcon={<OpenInNew />} href={source} target="_blank" rel="noopener">{t('newTab')}</Button>
      </Stack>
      <Panel hero icon={<CodeOutlined />} title={t('title')}>
        <Stack spacing={2}>
          <Typography variant="body2" color="text.secondary">{t('intro')}</Typography>
          <Autocomplete
            options={options}
            value={chosen ?? (device ? null : wholeOption)}
            onChange={(_event, option) => onNavigate(option?.id ? `${API_ROUTE}/${encodeURIComponent(option.id)}` : API_ROUTE)}
            getOptionLabel={option => option.location ? `${option.name} · ${option.location}` : option.name}
            isOptionEqualToValue={(option, value) => option.id === value.id}
            groupBy={option => option.location}
            disableClearable={!device}
            sx={{ maxWidth: 520 }}
            renderInput={params => (
              <TextField {...params} label={t('scope')} helperText={device && !chosen ? t('noDevice') : t('deviceHint')}
                error={!!device && !chosen} />
            )} />
          <Alert severity="info">{t('tryNote')} {t('tokenNote')}</Alert>
          {unencrypted && <Alert severity="warning">{t('lanNote')}</Alert>}
        </Stack>
      </Panel>
      <Card sx={{ p: 0, overflow: 'hidden' }}>
        <Box component="iframe" key={source} src={source} title={t('frame')} data-testid="api-frame"
          sx={{ display: 'block', width: '100%', height: { xs: '75vh', md: 'calc(100vh - 160px)' }, minHeight: 560, border: 0 }} />
      </Card>
    </Stack>
  );
}
