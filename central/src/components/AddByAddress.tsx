import { Accordion, AccordionDetails, AccordionSummary, Alert, Button, Chip, CircularProgress, MenuItem, Stack, TextField, Typography } from '@mui/material';
import ExpandMore from '@mui/icons-material/ExpandMore';
import LanOutlined from '@mui/icons-material/LanOutlined';
import { useState } from 'react';
import { AccountFields, accountKey, accountReady, ApiError, defineMessages, driverAccount, driverAccountHelp, driverAccountLogin, driverAddressHint, driverTitle, useI18n, useMessages, type AccountHint, type AccountValue } from '@george-home/shared-ui';
import { shortDeviceName } from '@george-home/shared-ui';
import { DifficultyChip } from './DifficultyChip';
import type { CentralApi, ManualDriver } from '../data/api';

const messages = defineMessages({
  hu: {
    title: 'Hozzáadás cím alapján',
    hint: 'Olyan meghajtók, amelyek nem keresik meg maguktól az eszközt (pl. egy hozzájárulóként beküldött bekötés). Add meg az eszköz címét (IP-cím, név vagy azonosító): a vezérlő a meghajtóval megnézi, hogy válaszol-e ott.',
    driver: 'Meghajtó',
    address: 'Cím',
    addressHint: 'Pl. 192.168.1.40 vagy 192.168.1.40:8080',
    name: 'Név',
    add: 'Hozzáadás',
    adding: 'Kapcsolódás…',
    experimental: 'Kísérleti',
    error_invalid_address: 'Ez nem cím: betűk, számok és a . : - _ jelek lehetnek benne, legfeljebb 128 karakter; vagy egy Modbus-cím (modbus://…, rtu://…, serial:/dev/…).',
    error_already_added: 'Ez az eszköz már hozzá van adva ehhez a vezérlőhöz.',
    error_unreachable: 'Az eszköz nem válaszolt ezen a címen. Be van kapcsolva, és elérhető a vezérlőről?',
    error_timeout: 'Az eszköz nem válaszolt időben ezen a címen.',
    error_auth_failed: 'Az eszköz nem engedte be a vezérlőt (jelszó vagy kulcs kellene).',
    error_auth_failed_account: 'Az eszköz nem fogadta el a fiókot: add meg (vagy javítsd) a {account} e-mail-címét és jelszavát.',
    error_auth_failed_key: 'Az eszköz ezt kéri: {account}. Add meg (vagy javítsd).',
    error_verify_code: 'A gyártó kódot küldött e-mailben vagy SMS-ben, hogy ellenőrizze, te vagy-e a fiók gazdája: írd be az Ellenőrző kód mezőbe, és próbáld újra.',
    error_captcha_needed: 'A gyártó captchát (képes ellenőrző kódot) kér: írd be a képen látható karaktereket a Captcha mezőbe, és próbáld újra.',
    error_not_in_account: 'Ez az eszköz nincs a megadott fiókban. Lehet, hogy egy másik (pl. egy családtag) fiókjában van.',
    error_unsupported_device: 'A meghajtó nem ismerte fel az eszközt ezen a címen.',
    error_driver_unavailable: 'Ezen a vezérlőn ez a meghajtó nem töltődött be.',
    error_invalid_name: 'A név 1–80 karakter legyen.',
    errorOther: 'Nem sikerült: {error}',
  },
  en: {
    title: 'Add by address',
    hint: 'Drivers that do not find their devices by themselves (e.g. a contributed integration). Give the device’s address (IP address, host name or id): the controller checks with the driver that it answers there.',
    driver: 'Driver',
    address: 'Address',
    addressHint: 'E.g. 192.168.1.40 or 192.168.1.40:8080',
    name: 'Name',
    add: 'Add',
    adding: 'Connecting…',
    experimental: 'Experimental',
    error_invalid_address: 'That is not an address: letters, digits and . : - _ only, at most 128 characters; or a Modbus address (modbus://…, rtu://…, serial:/dev/…).',
    error_already_added: 'This device is already added to this controller.',
    error_unreachable: 'The device did not answer at this address. Is it on, and reachable from the controller?',
    error_timeout: 'The device did not answer in time at this address.',
    error_auth_failed: 'The device did not let the controller in (a password or key would be needed).',
    error_auth_failed_account: 'The device did not take the account: give (or correct) the e-mail address and password of its {account}.',
    error_auth_failed_key: 'The device asks for this: {account}. Give it (or correct it).',
    error_verify_code: 'The maker sent a code by e-mail or SMS to check you own the account: type it in the Verification code field and try again.',
    error_captcha_needed: 'The maker asks for a captcha: type the characters in the picture into the Captcha field and try again.',
    error_not_in_account: 'This device is not in the account given. It may be in another account (e.g. a family member’s).',
    error_unsupported_device: 'The driver did not recognise the device at this address.',
    error_driver_unavailable: 'This driver did not load on this controller.',
    error_invalid_name: 'The name is 1–80 characters.',
    errorOther: 'It did not work: {error}',
  },
});

/** Adds a contributed driver's device by its address (admins, in the add-device dialog). */
export function AddByAddress({ target, drivers, api, onAdded }: {
  target: string; drivers: ManualDriver[] | undefined; api: CentralApi; onAdded: (name: string) => void;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [driver, setDriver] = useState('');
  const [address, setAddress] = useState('');
  const [name, setName] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [errorCode, setErrorCode] = useState<string>();
  const [hint, setHint] = useState<AccountHint>();
  const [accountValue, setAccountValue] = useState<AccountValue>({ username: '', password: '' });
  if (!drivers?.length) return null;
  const chosen = drivers.find(item => item.driver === driver);
  // A driver whose devices are bound to the maker's account (e.g. the TP-Link ID): its e-mail address and password.
  const account = chosen ? driverAccount(chosen.driver, language) : undefined;
  const login = driverAccountLogin(chosen?.driver);
  const ready = !!chosen && address.trim().length > 0 && name.trim().length > 0 && !working && !!api.addDevice;

  function pickDriver(value: string) {
    const next = drivers?.find(item => item.driver === value);
    setDriver(value);
    setName(current => current || shortDeviceName(next?.name ?? ''));
  }

  async function add() {
    if (!ready || !api.addDevice) return;
    setWorking(true);
    setError('');
    setErrorCode(undefined);
    setHint(undefined);
    try {
      await api.addDevice(target, { driver, address: address.trim(), name: name.trim(),
        ...(account && accountReady(accountValue, login) ? { key: accountKey(accountValue) } : {}) });
      onAdded(name.trim());
      setDriver('');
      setAddress('');
      setName('');
      setAccountValue({ username: '', password: '' });
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : undefined;
      setErrorCode(code);
      setHint(reason instanceof ApiError ? reason.hint : undefined);
      setError(code === 'auth_failed' && account ? t(login === 'key' ? 'error_auth_failed_key' : 'error_auth_failed_account', { account })
        : code && `error_${code}` in messages.hu ? t(`error_${code}` as 'error_unreachable')
        : t('errorOther', { error: reason instanceof Error ? reason.message : String(reason) }));
    } finally {
      setWorking(false);
    }
  }

  return (
    <Accordion disableGutters variant="outlined" sx={{ mt: 2, '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMore />}>
        <Stack direction="row" spacing={1} alignItems="center"><LanOutlined fontSize="small" /><Typography>{t('title')}</Typography></Stack>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" color="text.secondary" mb={2}>{t('hint')}</Typography>
        <Stack spacing={2}>
          {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
          <TextField select size="small" label={t('driver')} value={driver} onChange={event => pickDriver(event.target.value)}>
            {drivers.map(item => (
              <MenuItem key={item.driver} value={item.driver}>
                {driverTitle(item.driver, item.name, language)}
                {item.quality === 'draft' && <Chip size="small" variant="outlined" color="warning" label={t('experimental')} sx={{ ml: 1, height: 20 }} />}
                <DifficultyChip driver={item.driver} decorative />
              </MenuItem>
            ))}
          </TextField>
          <TextField size="small" label={t('address')} helperText={driverAddressHint(chosen?.driver, language) ?? t('addressHint')} value={address} disabled={!chosen}
            inputProps={{ maxLength: 128 }} onChange={event => setAddress(event.target.value)} />
          <TextField size="small" label={t('name')} value={name} disabled={!chosen} inputProps={{ maxLength: 80 }}
            onChange={event => setName(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') void add(); }} />
          {account && <AccountFields account={account} login={login} value={accountValue} onChange={setAccountValue} disabled={working}
            askCode={errorCode === 'verify_code' || !!accountValue.code} hint={hint}
            help={driverAccountHelp(chosen?.driver, language)} />}
          <Stack direction="row" justifyContent="flex-end">
            <Button variant="contained" disabled={!ready} onClick={() => void add()}
              startIcon={working ? <CircularProgress size={16} /> : undefined}>
              {working ? t('adding') : t('add')}
            </Button>
          </Stack>
        </Stack>
      </AccordionDetails>
    </Accordion>
  );
}
