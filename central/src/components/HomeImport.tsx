import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import { Alert, Button, CircularProgress, LinearProgress, List, ListItem, ListItemText, Stack, Typography } from '@mui/material';
import { useRef, useState } from 'react';
import { useI18n } from '@george-home/shared-ui';
import type { BroughtRules, CentralApi, ImportedHome } from '../data/api';
import type { accountMessages } from '../accountMessages';
import { ruleNotes, ruleTitle, whyItStays } from '../ruleMoves';
import { useAccountText } from './accountUi';

type Progress = 'working' | 'done' | { failure: string };

/** The rooms, the devices, the scenes and the automations of a Home Assistant's own backup: what comes over, what its user
 * has to add, then each device in turn, and after them the rules that use them. What fails (e.g. a device is switched off)
 * can be tried again. */
export function HomeImport({ api, target, waiting, onBack, onDone }: {
  api: CentralApi; target: string;
  /** Read already: the boot drive brought it, no file is asked for. */
  waiting?: ImportedHome;
  onBack: () => void; onDone: () => void;
}) {
  const { t, error: describe } = useAccountText();
  const locale = useI18n().locale.startsWith('hu') ? 'hu' : 'en';
  const file = useRef<HTMLInputElement>(null);
  const [share, setShare] = useState<number>();
  const [home, setHome] = useState<ImportedHome | undefined>(waiting);
  const [failure, setFailure] = useState<unknown>();
  const [progress, setProgress] = useState<Record<number, Progress>>({});
  const [running, setRunning] = useState(false);
  const [started, setStarted] = useState(false);
  const [brought, setBrought] = useState<BroughtRules>();

  const devices = (home?.devices ?? []).map((device, index) => ({ ...device, index }));
  const coming = devices.filter(device => !device.reason);
  const staying = devices.filter(device => device.reason);
  const added = coming.filter(device => progress[device.index] === 'done').length;
  const hasRules = home !== undefined && home.rules.moves.length + home.rules.left.length > 0;
  const possible = home !== undefined && coming.length + home.rules.moves.length > 0;
  const tried = started && !running;
  const complete = added === coming.length && (brought !== undefined || !hasRules);

  async function read(chosen: File) {
    setFailure(undefined);
    setHome(undefined);
    setProgress({});
    setStarted(false);
    setBrought(undefined);
    setShare(0);
    try {
      setHome(await api.readHomeBackup!(chosen, setShare));
    } catch (reason) {
      setFailure(reason);
    } finally {
      setShare(undefined);
    }
  }

  async function take() {
    if (!home) return;
    setFailure(undefined);
    setStarted(true);
    setRunning(true);
    for (const device of coming.filter(item => progress[item.index] !== 'done')) {
      setProgress(state => ({ ...state, [device.index]: 'working' }));
      let result: Progress = 'done';
      try {
        await api.importHomeDevice!(home.id, device.index, target);
      } catch (reason) {
        result = { failure: describe(reason) };
      }
      setProgress(state => ({ ...state, [device.index]: result }));
    }
    if (hasRules) {
      try {
        setBrought(await api.bringHomeRules!(home.id));
      } catch (reason) {
        setFailure(reason);
      }
    }
    setRunning(false);
  }

  function finish() {
    // Its keys are not kept any longer than needed; they expire by themselves if this is not reached.
    if (home) void api.endHomeImport?.(home.id).catch(() => undefined);
    onDone();
  }

  const comingRules = brought?.moved ?? home?.rules.moves.map(rule => ({ ...rule, notes: [], enabled: true })) ?? [];
  const stayingRules = brought?.left ?? home?.rules.left ?? [];
  const reason = (code: string) => t(`haReason_${code}` as keyof typeof accountMessages.hu);

  return (
    <Stack spacing={2}>
      {failure !== undefined && <Alert severity="error">{describe(failure)}</Alert>}
      {!home && <Typography variant="body2">{t('haHow')}</Typography>}
      <input ref={file} type="file" accept=".tar,application/x-tar" hidden data-testid="ha-backup" onChange={event => {
        const chosen = event.target.files?.[0];
        event.target.value = '';
        if (chosen) void read(chosen);
      }} />
      {share !== undefined && (
        <Stack spacing={1} role="status">
          <Typography variant="body2">{t('haSending', { percent: Math.floor(share * 100) })}</Typography>
          <LinearProgress variant={share < 1 ? 'determinate' : 'indeterminate'} value={share * 100} />
        </Stack>
      )}
      {home && (
        <>
          <Typography>{t('haFound', { name: home.name ?? t('haUnnamed'), devices: coming.length, left: staying.length })}</Typography>
          {!possible && <Alert severity="info">{t('haNothing')}</Alert>}
          {coming.length > 0 && (
            <List dense disablePadding aria-label={t('haComes')} subheader={<Typography variant="subtitle2">{t('haComes')}</Typography>}>
              {coming.map(device => {
                const state = progress[device.index];
                return (
                  <ListItem key={device.index} disableGutters secondaryAction={state === 'working' ? <CircularProgress size={18} aria-label={t('haAdding')} />
                    : state === 'done' ? <CheckCircleOutlined color="success" titleAccess={t('haAdded')} /> : undefined}>
                    <ListItemText primary={device.name} secondary={typeof state === 'object' ? state.failure : device.room}
                      slotProps={{ secondary: { color: typeof state === 'object' ? 'error' : undefined } }} />
                  </ListItem>
                );
              })}
            </List>
          )}
          {staying.length > 0 && (
            <List dense disablePadding aria-label={t('haStays')} subheader={<Typography variant="subtitle2">{t('haStays')}</Typography>}>
              {staying.map(device => (
                <ListItem key={device.index} disableGutters><ListItemText primary={device.name} secondary={reason(device.reason!)} /></ListItem>
              ))}
            </List>
          )}
          {comingRules.length > 0 && (
            <List dense disablePadding aria-label={t('haRulesCome')} subheader={<Typography variant="subtitle2">{t('haRulesCome')}</Typography>}>
              {comingRules.map((rule, index) => (
                <ListItem key={index} disableGutters secondaryAction={brought && <CheckCircleOutlined color="success" titleAccess={t('haAdded')} />}>
                  <ListItemText primary={ruleTitle(locale, rule)} secondary={ruleNotes(locale, rule) || undefined} />
                </ListItem>
              ))}
            </List>
          )}
          {stayingRules.length > 0 && (
            <List dense disablePadding aria-label={t('haRulesStay')} subheader={<Typography variant="subtitle2">{t('haRulesStay')}</Typography>}>
              {stayingRules.map((rule, index) => (
                <ListItem key={index} disableGutters><ListItemText primary={ruleTitle(locale, rule)} secondary={whyItStays(locale, rule)} /></ListItem>
              ))}
            </List>
          )}
          {coming.length > 0 && !tried && <Typography variant="body2" color="text.secondary">{t('haRoomTags')}</Typography>}
          {tried && <Alert severity={complete ? 'success' : 'warning'}>
            {complete ? `${t('haDone', { count: added })} ${t('haBothOff')}` : added === coming.length ? t('haRulesFailed') : t('haSome', { count: added, left: coming.length - added })}
          </Alert>}
        </>
      )}
      {possible && !complete && (
        <Button variant="contained" size="large" disabled={running} onClick={() => void take()}>
          {running ? t('haAdding') : tried ? t('haAgain') : t('haStart')}
        </Button>
      )}
      {home && tried && <Button variant={complete ? 'contained' : 'outlined'} size="large" onClick={finish}>{t('haFinish')}</Button>}
      {!tried && (
        <Button variant={home ? 'text' : 'contained'} size="large" disabled={share !== undefined || running} onClick={() => file.current?.click()}>
          {home ? t('haAnother') : t('haChoose')}
        </Button>
      )}
      {!tried && <Button disabled={share !== undefined || running} onClick={onBack}>{t('haBack')}</Button>}
    </Stack>
  );
}
