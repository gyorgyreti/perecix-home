/**
 * Account settings → two-step sign-in: on with the current password, the authenticator app's QR code (or its key)
 * and a first code; then the 10 backup codes, shown once. Off with the current password.
 */
import PhonelinkLockOutlined from '@mui/icons-material/PhonelinkLockOutlined';
import { Alert, Box, Button, Paper, Stack, TextField, Typography } from '@mui/material';
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import type { CentralApi } from '../data/api';
import { useAccountText } from './accountUi';
import { QrCode } from './RemoteAccessPanel';

type Stage = { kind: 'idle' } | { kind: 'password'; turningOn: boolean } | { kind: 'scan'; secret: string; uri: string }
  | { kind: 'codes'; codes: string[] };

export function TwoFactorSection({ api, Section }: {
  api: CentralApi; Section: (props: { icon: ReactNode; title: string; help: string; children?: ReactNode }) => ReactNode;
}) {
  const { t, error: describe, fieldError } = useAccountText();
  const [status, setStatus] = useState<{ enabled: boolean; backup_codes_left: number }>();
  const [stage, setStage] = useState<Stage>({ kind: 'idle' });
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [failure, setFailure] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const reload = useCallback(() => { void api.getAccount().then(account => setStatus(account.two_factor)); }, [api]);
  useEffect(reload, [reload]);
  if (!api.setupTwoFactor || !status) return null;

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setFailure(undefined);
    try {
      await action();
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  };
  const submitPassword = (event: FormEvent) => {
    event.preventDefault();
    if (stage.kind !== 'password') return;
    void run(async () => {
      if (stage.turningOn) setStage({ kind: 'scan', ...(await api.setupTwoFactor!(password)) });
      else {
        await api.disableTwoFactor!(password);
        setStage({ kind: 'idle' });
        reload();
      }
      setPassword('');
    });
  };
  const submitCode = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      setStage({ kind: 'codes', codes: (await api.enableTwoFactor!(code)).backup_codes });
      setCode('');
      reload();
    });
  };
  const passwordError = fieldError(failure, 'current_password');
  const general = failure !== undefined && !passwordError && !fieldError(failure, 'code') ? describe(failure) : '';

  return (
    <Section icon={<PhonelinkLockOutlined />} title={t('twoFactorTitle')} help={t('twoFactorHelp')}>
      <Stack spacing={2}>
        {general && <Alert severity="error">{general}</Alert>}
        {stage.kind === 'idle' && (
          <Stack direction="row" alignItems="center" gap={2} flexWrap="wrap">
            <Typography variant="body2" sx={{ flex: 1 }}>
              {status.enabled ? t('twoFactorOn', { count: status.backup_codes_left }) : t('twoFactorOff')}
            </Typography>
            <Button variant="outlined" onClick={() => setStage({ kind: 'password', turningOn: !status.enabled })}>
              {status.enabled ? t('twoFactorDisable') : t('twoFactorStart')}
            </Button>
          </Stack>
        )}
        {stage.kind === 'password' && (
          <Stack component="form" spacing={2} onSubmit={submitPassword} noValidate>
            <TextField size="small" label={t('currentPassword')} type="password" autoComplete="current-password" autoFocus
              value={password} onChange={event => setPassword(event.target.value)} error={!!passwordError} helperText={passwordError} />
            <Stack direction="row" gap={1}>
              <Button type="submit" variant="contained" disabled={busy || !password}>
                {stage.turningOn ? t('twoFactorStart') : t('twoFactorDisable')}
              </Button>
              <Button onClick={() => { setStage({ kind: 'idle' }); setFailure(undefined); }}>{t('cancel')}</Button>
            </Stack>
          </Stack>
        )}
        {stage.kind === 'scan' && (
          <Stack component="form" spacing={2} onSubmit={submitCode} noValidate>
            <Typography variant="body2">{t('twoFactorScan')}</Typography>
            <Stack direction={{ xs: 'column', sm: 'row' }} gap={2} alignItems={{ sm: 'center' }}>
              <QrCode text={stage.uri} label={t('twoFactorTitle')} size={168} />
              <Typography variant="body2" sx={{ fontFamily: 'monospace', overflowWrap: 'anywhere' }}>{stage.secret}</Typography>
            </Stack>
            <TextField size="small" label={t('codeLabel')} autoComplete="one-time-code" value={code}
              slotProps={{ htmlInput: { inputMode: 'numeric', maxLength: 6 } }}
              onChange={event => setCode(event.target.value)} error={!!fieldError(failure, 'code')} helperText={fieldError(failure, 'code')} />
            <Stack direction="row" gap={1}>
              <Button type="submit" variant="contained" disabled={busy || code.trim().length < 6}>{t('twoFactorConfirm')}</Button>
              <Button onClick={() => { setStage({ kind: 'idle' }); setFailure(undefined); }}>{t('cancel')}</Button>
            </Stack>
          </Stack>
        )}
        {stage.kind === 'codes' && (
          <Stack spacing={2}>
            <Alert severity="warning">{t('twoFactorBackup')}</Alert>
            <Paper variant="outlined" sx={{ p: 2 }}>
              <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(2, max-content)', columnGap: 4, rowGap: 0.5, fontFamily: 'monospace' }}>
                {stage.codes.map(item => <span key={item}>{item}</span>)}
              </Box>
            </Paper>
            <Box><Button variant="contained" onClick={() => setStage({ kind: 'idle' })}>{t('twoFactorDone')}</Button></Box>
          </Stack>
        )}
      </Stack>
    </Section>
  );
}
