import { Alert, Box, Button, Card, Stack, Step, StepLabel, Stepper, TextField, Typography } from '@mui/material';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, useI18n } from '@george-home/shared-ui';
import type { CentralApi, ImportedHome, RegistrationData } from '../data/api';
import { useAccountText } from './accountUi';
import { HomeImport } from './HomeImport';

interface SetupWizardProps {
  /** The first account is there and signed in: the home's name comes next. */
  accountMade: boolean;
  onAccount: (data: RegistrationData) => Promise<void>;
  homeName?: string;
  /** Absent until the home's own controller has reported in. */
  onHomeName?: (name: string) => Promise<void>;
  onFindDevices?: () => void;
  /** The rooms and devices of a Home Assistant's backup, on this home's controller. */
  importer?: { api: CentralApi; target: string };
  /** Somebody else made the first account meanwhile: sign-in instead. */
  onAlreadySetUp: () => void;
  onDone: () => void;
}

/** A new home's first start: its first account (the admin), its name, then its devices. */
export function SetupWizard({ accountMade, onAccount, homeName, onHomeName, onFindDevices, importer, onAlreadySetUp, onDone }: SetupWizardProps) {
  const { t, error: describe, fieldError } = useAccountText();
  const { language } = useI18n();
  const [named, setNamed] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [repeat, setRepeat] = useState('');
  const [name, setName] = useState('');
  const [home, setHome] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [importing, setImporting] = useState(false);
  const [waiting, setWaiting] = useState<ImportedHome>();
  const [failure, setFailure] = useState<unknown>();
  const step = !accountMade ? 0 : named ? 2 : 1;
  const api = importer?.api;

  useEffect(() => {
    if (step !== 2 || !api?.waitingHome) return;
    let gone = false;
    api.waitingHome().then(found => {
      if (gone || !found) return;
      setWaiting(found);
      setImporting(true);
    }).catch(() => undefined);  // the devices can be added in the other ways too
    return () => { gone = true; };
  }, [step, api]);

  const mismatch = repeat.length > 0 && repeat !== password;
  const homeValue = home ?? homeName ?? '';

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setFailure(undefined);
    try {
      if (step === 0) {
        await onAccount({ email, password, name: name.trim() || undefined, language });
        setPassword('');
        setRepeat('');
      } else if (step === 1) {
        if (homeValue.trim() !== homeName) await onHomeName?.(homeValue.trim());
        setNamed(true);
      }
    } catch (reason) {
      setFailure(reason);
    } finally {
      setBusy(false);
    }
  }

  const emailError = fieldError(failure, 'email');
  const passwordError = fieldError(failure, 'password');
  const nameError = fieldError(failure, 'name');
  const generalError = failure !== undefined && !emailError && !passwordError && !nameError ? describe(failure) : '';
  const taken = failure instanceof ApiError && failure.code === 'already_set_up';
  const title = [t('setupAccountTitle'), t('setupHomeTitle'), importing ? t('haTitle') : t('setupDevicesTitle')][step];
  const hint = [t('setupAccountHint'), t('setupHomeHint'), importing ? t('haHint') : t('setupDevicesHint')][step];

  return (
    <Box sx={{ minHeight: '70vh', display: 'grid', placeItems: 'center' }}>
      <Card component="form" noValidate onSubmit={submit} aria-label={title} sx={{ width: '100%', maxWidth: 460, p: { xs: 3, sm: 4 } }}>
        <Stack spacing={2.5}>
          <Stepper activeStep={step} alternativeLabel>
            {[t('setupStepAccount'), t('setupStepHome'), t('setupStepDevices')].map(label => (
              <Step key={label}><StepLabel>{label}</StepLabel></Step>
            ))}
          </Stepper>
          <Box>
            <Typography variant="h5" component="h1" gutterBottom>{title}</Typography>
            <Typography variant="body2" color="text.secondary">{hint}</Typography>
          </Box>
          {generalError && (
            <Alert severity="error" action={taken ? <Button color="inherit" size="small" onClick={onAlreadySetUp}>{t('setupToLogin')}</Button> : undefined}>
              {generalError}
            </Alert>
          )}
          {step === 0 && (
            <>
              <TextField label={t('nameOptional')} autoComplete="name" value={name} onChange={event => setName(event.target.value)}
                error={!!nameError} helperText={nameError} />
              <TextField label={t('email')} type="email" required autoComplete="email" value={email}
                onChange={event => setEmail(event.target.value)} error={!!emailError} helperText={emailError ?? t('setupEmailHelp')} />
              <TextField label={t('password')} type="password" required autoComplete="new-password" value={password}
                onChange={event => setPassword(event.target.value)} error={!!passwordError} helperText={passwordError ?? t('passwordHelp')} />
              <TextField label={t('passwordRepeat')} type="password" required autoComplete="new-password" value={repeat}
                onChange={event => setRepeat(event.target.value)} error={mismatch} helperText={mismatch ? t('passwordMismatch') : undefined} />
              <Button type="submit" variant="contained" size="large" disabled={busy || !email.trim() || !password || !repeat || mismatch}>
                {t('registerButton')}
              </Button>
            </>
          )}
          {step === 1 && (
            <>
              <TextField label={t('setupHomeName')} required value={homeValue} autoFocus onChange={event => setHome(event.target.value)}
                slotProps={{ htmlInput: { maxLength: 60 } }} />
              <Button type="submit" variant="contained" size="large" disabled={busy || !homeValue.trim() || !onHomeName}>{t('setupNext')}</Button>
            </>
          )}
          {step === 2 && importing && importer && <HomeImport {...importer} waiting={waiting} onBack={() => setImporting(false)} onDone={onDone} />}
          {step === 2 && !importing && (
            <>
              <Button variant="contained" size="large" disabled={!onFindDevices} onClick={onFindDevices}>{t('setupFindDevices')}</Button>
              {importer?.api.readHomeBackup && <Button variant="outlined" onClick={() => setImporting(true)}>{t('setupFromHa')}</Button>}
              <Button onClick={onDone}>{t('setupLater')}</Button>
            </>
          )}
        </Stack>
      </Card>
    </Box>
  );
}
