import { Alert, AlertTitle, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Tooltip, Typography } from '@mui/material';
import LoopOutlined from '@mui/icons-material/LoopOutlined';
import PauseCircleOutline from '@mui/icons-material/PauseCircleOutline';
import { useState, type ReactNode } from 'react';
import { ApiError, defineMessages, quoted, useI18n, useMessages } from '@george-home/shared-ui';
import type { Automation, AutomationInput, AutomationsData } from '../data/api';

const messages = defineMessages({
  hu: {
    loopTitle: 'Kör várható',
    loopText: 'Ez az automatizmus kört alkot ezekkel: {names}. Egymást indítják, és addig futnak, amíg valamelyiket ki nem kapcsolod.',
    blockedTitle: 'Az automatizmust leállítottuk',
    blockedText: '1 percen belül {runs}-nál többször futott volna, ezért a központ leállította: valószínűleg egy másik automatizmus vagy egy eszköz körbe indítja. Újraindítás előtt add meg, percenként legfeljebb hányszor fusson.',
    limitLabel: 'Legfeljebb hányszor fusson percenként?',
    limitHelp: '1 és 100 között. A futások egyenletesen oszlanak el (pl. 20/perc: legfeljebb 3 másodpercenként).',
    limitInvalid: '1 és 100 közötti egész számot adj meg.',
    tickNote: 'A központ 2 másodpercenként vizsgálja a feltételeket, így a gyakorlatban kb. 30/perc a legtöbb.',
    warningTitle: 'Figyelem',
    warning: 'Nem minden eszköz bírja a gyakori kapcsolgatást: a relék kopnak, egyes eszközök túlmelegedhetnek vagy hibásan működhetnek. Az eszközök esetleges károsodásáért nem vállalunk felelősséget.',
    cancel: 'Mégse',
    save: 'Mentés ezzel a korláttal',
    chipLimit: 'Kör · legfeljebb {limit}/perc',
    chipLimitHint: 'Kört alkot más automatizmusokkal; percenként legfeljebb ennyiszer fut.',
    chipLoop: 'Kör, korlát nélkül',
    chipLoopHint: 'Kört alkot ezekkel: {names}. Mentsd újra, és adj meg korlátot.',
    chipBlocked: 'Leállítva: túl sokszor futott',
    chipBlockedHint: '1 percen belül {runs}-nál többször futott volna. Bekapcsoláskor megadhatod, percenként hányszor fusson.',
    bannerTitle: 'Leállítottunk {count} automatizmust',
    bannerOne: '„{name}” 1 percen belül {runs}-nál többször futott volna, ezért leállítottuk: valószínűleg egy másik automatizmus vagy egy eszköz körbe indítja.',
    bannerMany: 'Ezek 1 percen belül {runs}-nál többször futottak volna, ezért leállítottuk őket: {names}.',
    bannerOpen: 'Megnyitás',
  },
  en: {
    loopTitle: 'A loop is expected',
    loopText: 'This automation forms a loop with: {names}. They start each other and keep running until one of them is turned off.',
    blockedTitle: 'The automation was stopped',
    blockedText: 'It would have run more than {runs} times within a minute, so the central stopped it: another automation or a device probably keeps starting it. Before turning it on again, set how many times a minute it may run.',
    limitLabel: 'At most how many times a minute?',
    limitHelp: '1 to 100. The runs are spread evenly (e.g. 20/min: at most every 3 seconds).',
    limitInvalid: 'Enter a whole number from 1 to 100.',
    tickNote: 'The central checks the conditions every 2 seconds, so in practice about 30/min is the most.',
    warningTitle: 'Warning',
    warning: 'Not every device takes frequent switching well: relays wear out, some devices may overheat or misbehave. We accept no liability for any damage to the devices.',
    cancel: 'Cancel',
    save: 'Save with this limit',
    chipLimit: 'Loop · at most {limit}/min',
    chipLimitHint: 'It forms a loop with other automations; it runs at most this many times a minute.',
    chipLoop: 'Loop, no limit',
    chipLoopHint: 'It forms a loop with: {names}. Save it again and set a limit.',
    chipBlocked: 'Stopped: ran too often',
    chipBlockedHint: 'It would have run more than {runs} times within a minute. When you turn it on you can set how often it may run.',
    bannerTitle: '{count} automation(s) stopped',
    bannerOne: '“{name}” would have run more than {runs} times within a minute, so it was stopped: another automation or a device probably keeps starting it.',
    bannerMany: 'These would have run more than {runs} times within a minute, so they were stopped: {names}.',
    bannerOpen: 'Open',
  },
});

// The central's limit for automations without a loop limit (automations.py RUNAWAY_RUNS).
const RUNAWAY_RUNS = 7;

type Ask = { kind: 'loop' | 'blocked'; names: string[]; resolve: (limit: number | null) => void };

/** Saving an automation: if it forms a loop, or the central stopped it, the owner sets a limit first. */
export function useLoopGuard() {
  const [ask, setAsk] = useState<Ask>();

  async function save(input: AutomationInput, send: (input: AutomationInput) => Promise<AutomationsData>) {
    try {
      return await send(input);
    } catch (reason) {
      if (!(reason instanceof ApiError) || (reason.code !== 'loop_detected' && reason.code !== 'limit_required')) throw reason;
      let names: string[] = [];
      try {
        names = JSON.parse(reason.fieldErrors?.loop ?? '[]') as string[];
      } catch {
        names = [];
      }
      const limit = await new Promise<number | null>(resolve =>
        setAsk({ kind: reason.code === 'loop_detected' ? 'loop' : 'blocked', names, resolve }));
      setAsk(undefined);
      return limit === null ? undefined : send({ ...input, loop_limit: limit });
    }
  }

  const dialog = ask ? <LoopLimitDialog ask={ask} initial={6} /> : null;
  return { save, dialog };
}

function LoopLimitDialog({ ask, initial }: { ask: Ask; initial: number }) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const [value, setValue] = useState(String(initial));
  const limit = Number(value);
  const valid = Number.isInteger(limit) && limit >= 1 && limit <= 100;
  return (
    <Dialog open onClose={() => ask.resolve(null)} fullWidth maxWidth="sm">
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        {ask.kind === 'loop' ? <LoopOutlined color="warning" /> : <PauseCircleOutline color="error" />}
        {ask.kind === 'loop' ? t('loopTitle') : t('blockedTitle')}
      </DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} pt={0.5}>
          <Typography>
            {ask.kind === 'loop' ? t('loopText', { names: ask.names.map(name => quoted(name, language)).join(', ') }) : t('blockedText', { runs: RUNAWAY_RUNS })}
          </Typography>
          <TextField label={t('limitLabel')} type="number" value={value} onChange={event => setValue(event.target.value)}
            error={!valid} helperText={valid ? t('limitHelp') : t('limitInvalid')} autoFocus sx={{ maxWidth: 320 }}
            slotProps={{ htmlInput: { min: 1, max: 100, step: 1 } }} />
          <Typography variant="body2" color="text.secondary">{t('tickNote')}</Typography>
          <Alert severity="warning"><AlertTitle>{t('warningTitle')}</AlertTitle>{t('warning')}</Alert>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={() => ask.resolve(null)}>{t('cancel')}</Button>
        <Button variant="contained" disabled={!valid} onClick={() => ask.resolve(limit)}>{t('save')}</Button>
      </DialogActions>
    </Dialog>
  );
}

/** On an automation's card: its loop limit, a loop without one, or that the central stopped it. */
export function LoopChips({ automation }: { automation: Automation }) {
  const t = useMessages(messages);
  const chips: ReactNode[] = [];
  if (automation.blocked_at && !automation.enabled) {
    chips.push(<Tooltip key="blocked" title={t('chipBlockedHint', { runs: RUNAWAY_RUNS })}>
      <Chip size="small" color="error" variant="outlined" icon={<PauseCircleOutline />} label={t('chipBlocked')} /></Tooltip>);
  }
  if (automation.loop_limit) {
    chips.push(<Tooltip key="limit" title={t('chipLimitHint')}>
      <Chip size="small" variant="outlined" icon={<LoopOutlined />} label={t('chipLimit', { limit: automation.loop_limit })} /></Tooltip>);
  } else if (automation.loop?.length) {
    chips.push(<Tooltip key="loop" title={t('chipLoopHint', { names: automation.loop.join(', ') })}>
      <Chip size="small" color="warning" variant="outlined" icon={<LoopOutlined />} label={t('chipLoop')} /></Tooltip>);
  }
  return chips.length ? <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>{chips}</Stack> : null;
}

/** On the overview: automations the central stopped for running too often. */
export function BlockedAutomations({ items, onOpen }: {
  items?: { id: string; name: string; blocked_at: number; runs: number }[]; onOpen: () => void;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  if (!items?.length) return null;
  const runs = items[0].runs;
  return (
    <Alert severity="error" icon={<PauseCircleOutline />} sx={{ mb: 2 }}
      action={<Button color="inherit" size="small" onClick={onOpen}>{t('bannerOpen')}</Button>}>
      <AlertTitle>{t('bannerTitle', { count: items.length })}</AlertTitle>
      <Box>{items.length === 1 ? t('bannerOne', { name: items[0].name, runs })
        : t('bannerMany', { runs, names: items.map(item => quoted(item.name, language)).join(', ') })}</Box>
    </Alert>
  );
}
