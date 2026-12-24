import { Alert, Box, Button, Card, Link, Stack, TextField, Typography } from '@mui/material';
import { useState, type FormEvent } from 'react';
import { ApiError } from '@george-home/shared-ui';
import { useI18n, useMessages } from '@george-home/shared-ui';
import { appMessages } from '../messages';
import type { RegistrationData } from '../data/api';
import { useAccountText } from './accountUi';

export type AuthMode = 'login' | 'register' | 'forgot';

interface AuthPageProps {
  mode: AuthMode;
  onModeChange: (mode: AuthMode) => void;
  onLogin: (email: string, password: string, code?: string) => Promise<void>;
  onRegister: (data: RegistrationData) => Promise<void>;
  /** A forgotten password's link by email; absent: no "forgot" link. */
  onForgot?: (email: string, language: string) => Promise<void>;
  /** An installed home: no word of a development environment. */
  installed?: boolean;
}

/** Sign-in and registration: email and password are required, the name is optional. */
export function AuthPage({ mode, onModeChange, onLogin, onRegister, onForgot, installed }: AuthPageProps) {
  const app = useMessages(appMessages);
  const { t, error: describe, fieldError } = useAccountText();
  const { language } = useI18n();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>();
  const [sent, setSent] = useState(false);
  const [needCode, setNeedCode] = useState(false);  // the password was right: the app's code comes next
  const [code, setCode] = useState('');
  const registering = mode === 'register';
  const forgetting = mode === 'forgot';
  const mismatch = registering && repeat.length > 0 && repeat !== password;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setFailure(undefined);
    try {
      if (forgetting) {
        await onForgot?.(email, language);
        setSent(true);
      } else if (registering) await onRegister({ email, password, name: name.trim() || undefined, language });
      else await onLogin(email, password, needCode ? code : undefined);
      setPassword('');
      setNeedCode(false);
      setCode('');
      setRepeat('');
    } catch (reason) {
      if (reason instanceof ApiError && reason.code === 'code_required') setNeedCode(true);
      else setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const switchTo = (next: AuthMode) => {
    setFailure(undefined);
    setRepeat('');
    setSent(false);
    onModeChange(next);
  };

  const emailError = fieldError(failure, 'email');
  const passwordError = fieldError(failure, 'password');
  // Field errors are shown at the field; anything else above the form.
  const generalError = failure !== undefined && !emailError && !passwordError ? describe(failure) : '';

  if (forgetting) {
    return (
      <Box sx={{ minHeight: '70vh', display: 'grid', placeItems: 'center' }}>
        <Card component="form" noValidate onSubmit={submit} aria-label={t('forgotTitle')} sx={{ width: '100%', maxWidth: 420, p: { xs: 3, sm: 4 } }}>
          <Stack spacing={2}>
            <Box>
              <Typography variant="h5" component="h1">{t('forgotTitle')}</Typography>
              <Typography variant="body2" color="text.secondary">{t('forgotSubtitle')}</Typography>
            </Box>
            {generalError && <Alert severity="error">{generalError}</Alert>}
            {sent ? <Alert severity="success">{t('forgotSent')}</Alert> : (
              <>
                <TextField label={t('email')} type="email" required autoComplete="email" value={email} autoFocus
                  onChange={event => setEmail(event.target.value)} error={!!emailError} helperText={emailError} />
                <Button type="submit" variant="contained" size="large" disabled={busy || !email.trim()}>{t('forgotButton')}</Button>
              </>
            )}
            <Link component="button" type="button" variant="body2" onClick={() => switchTo('login')} sx={{ alignSelf: 'center' }}>
              {t('backToLogin')}
            </Link>
          </Stack>
        </Card>
      </Box>
    );
  }

  return (
    <Box sx={{ minHeight: '70vh', display: 'grid', placeItems: 'center' }}>
      <Card component="form" noValidate onSubmit={submit} aria-label={registering ? t('registerTitle') : app('loginTitle')}
        sx={{ width: '100%', maxWidth: 420, p: { xs: 3, sm: 4 } }}>
        <Stack spacing={2}>
          <Box>
            <Typography variant="h5" component="h1">{registering ? t('registerTitle') : app('loginTitle')}</Typography>
            <Typography variant="body2" color="text.secondary">{registering ? t('registerSubtitle') : installed ? 'Perecix Home' : app('loginSubtitle')}</Typography>
          </Box>
          {generalError && <Alert severity="error">{generalError}</Alert>}
          {registering && (
            <TextField label={t('nameOptional')} autoComplete="name" value={name} onChange={event => setName(event.target.value)}
              error={!!fieldError(failure, 'name')} helperText={fieldError(failure, 'name')} />
          )}
          <TextField label={t('email')} type="email" required autoComplete="email" value={email}
            onChange={event => setEmail(event.target.value)} error={!!emailError} helperText={emailError} />
          <TextField label={t('password')} type="password" required value={password}
            autoComplete={registering ? 'new-password' : 'current-password'}
            onChange={event => setPassword(event.target.value)} error={!!passwordError}
            helperText={passwordError ?? (registering ? t('passwordHelp') : undefined)} />
          {registering && (
            <TextField label={t('passwordRepeat')} type="password" required autoComplete="new-password" value={repeat}
              onChange={event => setRepeat(event.target.value)} error={mismatch}
              helperText={mismatch ? t('passwordMismatch') : undefined} />
          )}
          {registering && <Typography variant="body2" color="text.secondary">{t('registerInfo')}</Typography>}
          {needCode && !registering && (
            <TextField label={t('codeLabel')} required autoFocus autoComplete="one-time-code" value={code}
              slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 12 } }}
              onChange={event => setCode(event.target.value)} helperText={t('codeHint')} />
          )}
          <Button type="submit" variant="contained" size="large"
            disabled={busy || !email.trim() || !password || (registering && (!repeat || mismatch)) || (needCode && !code.trim())}>
            {registering ? t('registerButton') : app('login')}
          </Button>
          {!registering && onForgot && (
            <Link component="button" type="button" variant="body2" onClick={() => switchTo('forgot')} sx={{ alignSelf: 'center' }}>
              {t('forgotLink')}
            </Link>
          )}
          <Link component="button" type="button" variant="body2" onClick={() => switchTo(registering ? 'login' : 'register')}
            sx={{ alignSelf: 'center' }}>
            {registering ? t('toLogin') : t('toRegister')}
          </Link>
          {!installed && <Typography variant="caption" color="text.secondary">{app('devNotice')}</Typography>}
        </Stack>
      </Card>
    </Box>
  );
}

export const RESET_ROUTE = '#/new-password/';

/** The token of a password reset link ("#/new-password/<token>"), or null. */
export function readResetToken(hash: string) {
  return hash.startsWith(RESET_ROUTE) && hash.length > RESET_ROUTE.length ? decodeURIComponent(hash.slice(RESET_ROUTE.length)) : null;
}

/** The page a password reset link opens: the new password twice, then back to sign-in. */
export function ResetPasswordPage({ token, onReset, onDone }: {
  token: string; onReset: (token: string, password: string) => Promise<void>; onDone: () => void;
}) {
  const { t, error: describe, fieldError } = useAccountText();
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [failure, setFailure] = useState<unknown>();
  const mismatch = repeat.length > 0 && repeat !== password;
  const passwordError = fieldError(failure, 'password');

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setFailure(undefined);
    try {
      await onReset(token, password);
      setDone(true);
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Box sx={{ minHeight: '70vh', display: 'grid', placeItems: 'center' }}>
      <Card component="form" noValidate onSubmit={submit} aria-label={t('resetTitle')} sx={{ width: '100%', maxWidth: 420, p: { xs: 3, sm: 4 } }}>
        <Stack spacing={2}>
          <Box>
            <Typography variant="h5" component="h1">{t('resetTitle')}</Typography>
            <Typography variant="body2" color="text.secondary">{t('resetSubtitle')}</Typography>
          </Box>
          {failure !== undefined && !passwordError && <Alert severity="error">{describe(failure)}</Alert>}
          {done ? <Alert severity="success">{t('resetDone')}</Alert> : (
            <>
              <TextField label={t('password')} type="password" required autoComplete="new-password" value={password} autoFocus
                onChange={event => setPassword(event.target.value)} error={!!passwordError} helperText={passwordError ?? t('passwordHelp')} />
              <TextField label={t('passwordRepeat')} type="password" required autoComplete="new-password" value={repeat}
                onChange={event => setRepeat(event.target.value)} error={mismatch} helperText={mismatch ? t('passwordMismatch') : undefined} />
              <Button type="submit" variant="contained" size="large" disabled={busy || !password || !repeat || mismatch}>{t('resetButton')}</Button>
            </>
          )}
          <Link component="button" type="button" variant="body2" onClick={onDone} sx={{ alignSelf: 'center' }}>{t('backToLogin')}</Link>
        </Stack>
      </Card>
    </Box>
  );
}
