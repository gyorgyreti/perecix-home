import { Box, Collapse, IconButton, InputAdornment, Link, Stack, TextField, Typography } from '@mui/material';
import VisibilityOffOutlined from '@mui/icons-material/VisibilityOffOutlined';
import VisibilityOutlined from '@mui/icons-material/VisibilityOutlined';
import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { defineMessages, useMessages } from '../i18n';
import type { AccountHelp, AccountLogin } from '../capabilities/driverData';
import type { AccountHint } from '../types';

const messages = defineMessages({
  hu: {
    email: '{account}: e-mail-cím',
    username: '{account}: felhasználónév',
    hintDevice: 'Az eszköz saját fiókja. A vezérlő tárolja, soha nem mutatja meg, és nem küldi tovább.',
    password: '{account}: jelszó',
    hint: 'A gyártó alkalmazásának fiókja (amivel az eszközt az alkalmazásában használod). A vezérlő tárolja, soha nem mutatja meg, és nem küldi tovább.',
    show: 'Jelszó mutatása',
    hide: 'Jelszó elrejtése',
    key: '{account}',
    hintKey: 'Csak ha az eszköz kéri. A vezérlő tárolja, soha nem mutatja meg, és nem küldi tovább.',
    showKey: 'Kulcs mutatása',
    hideKey: 'Kulcs elrejtése',
    code: 'Ellenőrző kód',
    codeHint: 'A(z) {account} most küldte e-mailben vagy SMS-ben.',
    codeHintTo: 'A(z) {account} most küldte ide: {to}.',
    captcha: 'Captcha',
    captchaHint: 'Írd be a képen látható karaktereket.',
    captchaPicture: 'A(z) {account} captchája',
    noAccount: 'Nincs még fiókod?',
  },
  en: {
    email: '{account}: e-mail address',
    username: '{account}: user name',
    hintDevice: 'The device’s own account. The controller keeps it, never shows it and never sends it on.',
    password: '{account}: password',
    hint: 'The account of the maker’s app (the one you use the device with there). The controller keeps it, never shows it and never sends it on.',
    show: 'Show the password',
    hide: 'Hide the password',
    key: '{account}',
    hintKey: 'Only if the device asks for it. The controller keeps it, never shows it and never sends it on.',
    showKey: 'Show the key',
    hideKey: 'Hide the key',
    code: 'Verification code',
    codeHint: 'The {account} has just sent it by e-mail or SMS.',
    codeHintTo: 'The {account} has just sent it to {to}.',
    captcha: 'Captcha',
    captchaHint: 'Type the characters in the picture.',
    captchaPicture: 'The {account} captcha',
    noAccount: 'No account yet?',
  },
});

/** An account; `code`: the code its maker sent (e-mail, SMS) when it asked for one (error "verify_code");
 * `captcha`: the text of the captcha it showed (error "captcha_needed"). */
export interface AccountValue { username: string; password: string; code?: string; captcha?: string }

/** The key a device of an account driver is added with (what its driver gets): the account as JSON (with the
 * code the maker sent or the captcha's text, when there is one: the driver keeps the account without them). */
export function accountKey(value: AccountValue): string {
  const code = (value.code ?? '').trim();
  const captcha = (value.captcha ?? '').trim();
  return JSON.stringify({ username: value.username.trim(), password: value.password, ...(code ? { code } : {}),
    ...(captcha ? { captcha } : {}) });
}

/** Whether the account is filled in and fits (at most 200 characters as a key); a key alone needs no name. */
export function accountReady(value: AccountValue, login: AccountLogin = 'email'): boolean {
  return (login === 'key' || value.username.trim().length > 0) && value.password.trim().length > 0 && accountKey(value).length <= 200;
}

/** The e-mail address (or user name) and password of the account a device is bound to (e.g. the TP-Link ID, a
 * camera's own account). */
export function AccountFields({ account, value, onChange, disabled, login = 'email', askCode = false, hint, help }: {
  account: string; value: AccountValue; onChange: (value: AccountValue) => void; disabled?: boolean;
  /** How to make an account, for someone with none yet (the driver's account_help): behind a "No account yet?" link. */
  help?: AccountHelp;
  /** The maker sent a code to check it is the owner (error "verify_code"): a field for it. */
  askCode?: boolean;
  /** What the last refusal showed: where the maker sent its code, or a captcha's picture (a field for its text). */
  hint?: AccountHint;
  /** An e-mail address (a maker's cloud account), a user name (the device's own account, e.g. a camera's), or a
   * key alone (e.g. a meter's decryption key: one field, no name). */
  login?: AccountLogin;
}) {
  const t = useMessages(messages);
  const [shown, setShown] = useState(false);
  const [helping, setHelping] = useState(false);
  const captcha = hint?.captcha?.startsWith('data:image/') ? hint.captcha : undefined;
  // A new picture: the text typed for the last one is no longer it.
  const latest = useRef({ value, onChange });
  latest.current = { value, onChange };
  useEffect(() => {
    if (latest.current.value.captcha) latest.current.onChange({ ...latest.current.value, captcha: '' });
  }, [captcha]);
  // Not password fields: the browser would fill in the Perecix Home sign-in there; the secret is masked instead.
  const masked = { spellCheck: false, 'data-lpignore': 'true', 'data-1p-ignore': 'true',
    style: (shown ? {} : { WebkitTextSecurity: 'disc' }) as CSSProperties };
  return (
    <Stack spacing={1.5} data-testid="account-fields">
      {login !== 'key' && (
        <TextField size="small" label={t(login, { account })} value={value.username} disabled={disabled} fullWidth
          name="maker-account-email" autoComplete="off" inputProps={{ maxLength: 120, spellCheck: false, 'data-lpignore': 'true' }}
          onChange={event => onChange({ ...value, username: event.target.value })} />
      )}
      <TextField size="small" label={t(login === 'key' ? 'key' : 'password', { account })} value={value.password} disabled={disabled} fullWidth
        name="maker-account-password" autoComplete="off" helperText={t(login === 'key' ? 'hintKey' : login === 'username' ? 'hintDevice' : 'hint')} inputProps={{ maxLength: 120, ...masked }}
        onChange={event => onChange({ ...value, password: event.target.value })}
        InputProps={{ endAdornment: (
          <InputAdornment position="end">
            <IconButton aria-label={login === 'key' ? (shown ? t('hideKey') : t('showKey')) : shown ? t('hide') : t('show')} onClick={() => setShown(current => !current)} edge="end">
              {shown ? <VisibilityOffOutlined /> : <VisibilityOutlined />}
            </IconButton>
          </InputAdornment>
        ) }} />
      {captcha && (
        <Stack spacing={1} data-testid="account-captcha-box">
          <Box component="img" src={captcha} alt={t('captchaPicture', { account })} data-testid="account-captcha-picture"
            sx={{ alignSelf: 'flex-start', maxWidth: '100%', maxHeight: 80, borderRadius: 1, bgcolor: 'common.white' }} />
          <TextField size="small" label={t('captcha')} value={value.captcha ?? ''} disabled={disabled} fullWidth autoFocus
            name="maker-account-captcha" autoComplete="off" helperText={t('captchaHint')}
            inputProps={{ maxLength: 12, spellCheck: false, autoCapitalize: 'off', 'data-testid': 'account-captcha' }}
            onChange={event => onChange({ ...value, captcha: event.target.value })} />
        </Stack>
      )}
      {(askCode || hint?.sent_to !== undefined) && (
        <TextField size="small" label={t('code')} value={value.code ?? ''} disabled={disabled} fullWidth autoFocus={!captcha}
          name="maker-account-code" autoComplete="one-time-code"
          helperText={hint?.sent_to ? t('codeHintTo', { account, to: hint.sent_to }) : t('codeHint', { account })}
          inputProps={{ maxLength: 12, inputMode: 'numeric', spellCheck: false, 'data-testid': 'account-code' }}
          onChange={event => onChange({ ...value, code: event.target.value })} />
      )}
      {help && (
        <Box data-testid="account-help">
          <Link component="button" type="button" variant="body2" onClick={() => setHelping(current => !current)}
            aria-expanded={helping} data-testid="account-help-toggle">
            {t('noAccount')}
          </Link>
          <Collapse in={helping}>
            <Typography variant="body2" color="text.secondary" mt={1}>{help.text}</Typography>
            <Stack component="ul" spacing={0.5} sx={{ mt: 1, mb: 0, pl: 3 }}>
              {help.links.map(link => (
                <li key={link.url}>
                  <Link href={link.url} target="_blank" rel="noopener noreferrer" variant="body2">{link.label}</Link>
                </li>
              ))}
            </Stack>
          </Collapse>
        </Box>
      )}
    </Stack>
  );
}
