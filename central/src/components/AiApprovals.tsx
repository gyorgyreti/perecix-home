import SmartToyOutlined from '@mui/icons-material/SmartToyOutlined';
import { Alert, Box, Button, Card, Link, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { useMessages } from '@george-home/shared-ui';
import { aiMessages, type AiKey } from '../aiMessages';
import type { AiApproval, AiStopped, CentralApi } from '../data/api';

/** How long it still waits: minutes, or hours for a proposal (it waits a day). */
function expiresText(expiresAt: number, t: (key: AiKey, vars?: Record<string, string | number>) => string) {
  const minutes = Math.max(1, Math.round((expiresAt * 1000 - Date.now()) / 60000));
  return minutes > 90 ? t('approvalExpiresHours', { hours: Math.round(minutes / 60) }) : t('approvalExpires', { minutes });
}

/** The page that shows a proposal's cards itself (the floating card would only repeat it there). */
const proposalPage = (approval: AiApproval) => (approval.kind.startsWith('scene') ? '#/jelenetek' : '#/automatizmusok');

/** A scene or automation the AI proposes (new, changed or deleted). */
export const isProposal = (approval: AiApproval) => approval.kind.endsWith('_save') || approval.kind.endsWith('_delete');

/** What an approval asks, in the central's own record (never the AI's text): "Erkély aljzat – bekapcsolás". */
export function approvalText(approval: AiApproval, t: (key: AiKey, vars?: Record<string, string | number>) => string) {
  const summary = approval.summary;
  if (isProposal(approval)) {
    const kind = approval.kind.startsWith('scene') ? 'scene' : 'automation';
    return t(`proposal_${kind}_${summary.change ?? 'new'}` as AiKey, { name: summary[kind] ?? '' });
  }
  if (approval.kind === 'scene') return t('runScene', { name: summary.scene ?? '' });
  if (approval.kind === 'automation') return t('runAutomation', { name: summary.automation ?? '' });
  const place = [summary.device, summary.channel_name && summary.channel_name !== summary.device ? summary.channel_name : null]
    .filter(Boolean).join(' / ');
  let what = '';
  if (summary.set) {
    const values = Object.entries(summary.set);
    what = values.length === 1 && values[0][0] === 'on' ? t(values[0][1] ? 'turnOn' : 'turnOff')
      : values.map(([name, value]) => t('setValue', { name, value: String(value) })).join(', ');
  } else if (summary.action) {
    const key = `action_${summary.action}` as AiKey;
    what = key in aiMessages.hu ? t(key) : summary.action;
  }
  return `${place} – ${what}`;
}

/** The approval cards (top right on every page): what the user's AI asks, approved or rejected here with the user's
 * own sign-in; and the emergency stop's state with a way back. */
export function AiApprovals({ approvals, stopped, api, onNavigate, assistantOpen = false }: {
  approvals: AiApproval[]; stopped: AiStopped; api: CentralApi; onNavigate: (hash: string) => void;
  /** The assistant's window is open: the cards go beside it (on a phone, below its header), never over it. */
  assistantOpen?: boolean;
}) {
  const t = useMessages(aiMessages);
  const [busy, setBusy] = useState<string>();
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const changed = () => setHash(window.location.hash);
    window.addEventListener('hashchange', changed);
    return () => window.removeEventListener('hashchange', changed);
  }, []);
  // On the Scenes or Automations page its proposals are on the page itself.
  approvals = approvals.filter(approval => !(isProposal(approval) && hash === proposalPage(approval)));
  const [notice, setNotice] = useState<{ ok: boolean; text: string }>();
  useEffect(() => {  // a decision's result shows for a while, then goes
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(undefined), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);
  if (!approvals.length && !stopped && !notice) return null;

  async function decide(approval: AiApproval, approve: boolean) {
    if (!api.decideAiApproval) return;
    setBusy(approval.id);
    try {
      const done = await api.decideAiApproval(approval.id, approve);
      setNotice(!approve ? { ok: true, text: t('rejected') } : done.status === 'executed' ? { ok: true, text: t('approved') }
        : { ok: false, text: t('approvalFailed', { error: JSON.stringify((done as { result?: unknown }).result ?? '') }) });
    } catch (reason) {
      setNotice({ ok: false, text: t('approvalFailed', { error: reason instanceof Error ? reason.message : String(reason) }) });
    } finally {
      setBusy(undefined);
    }
  }

  return (
    <Stack gap={1} data-testid="ai-approvals" sx={{ position: 'fixed', top: { xs: assistantOpen ? 60 : 76, sm: 76 },
      right: { xs: 8, sm: assistantOpen ? 440 : 24 }, left: { xs: 8, sm: 'auto' },
      width: { sm: 400 }, zIndex: theme => theme.zIndex.snackbar }}>
      {stopped && (
        <Alert severity="warning" action={stopped === 'mine' && api.setAiStop ? (
          <Button color="inherit" size="small" onClick={() => void api.setAiStop!(false)}>{t('resume')}</Button>) : undefined}>
          {stopped === 'everyone' ? t('stoppedEveryone') : t('stopped')}
        </Alert>
      )}
      {notice && <Alert severity={notice.ok ? 'success' : 'error'} onClose={() => setNotice(undefined)}>{notice.text}</Alert>}
      {approvals.map(approval => (
        <Card key={approval.id} elevation={6} component="article" aria-label={t('approvalTitle')} data-testid="ai-approval" sx={{ p: 2 }}>
          <Stack direction="row" gap={1.5} alignItems="flex-start">
            <SmartToyOutlined color="secondary" />
            <Box sx={{ flex: 1, minWidth: 0 }}>
              <Typography fontWeight={650}>{t('approvalTitle')}</Typography>
              <Typography variant="body2" color="text.secondary">
                {t('approvalBy', { token: approval.token_name ?? 'AI' })} · {expiresText(approval.expires_at, t)}
              </Typography>
              <Typography sx={{ mt: 0.75 }} data-testid="ai-approval-text">
                {approval.target && approval.device_id ? (
                  <Link component="button" onClick={() => onNavigate(`#/eszkoz/${encodeURIComponent(approval.target!)}/${encodeURIComponent(approval.device_id!)}`)}
                    sx={{ textAlign: 'left' }}>{approvalText(approval, t)}</Link>
                ) : approvalText(approval, t)}
              </Typography>
              <Stack direction="row" gap={1} justifyContent="flex-end" sx={{ mt: 1.5 }}>
                {isProposal(approval) && (
                  <Button onClick={() => onNavigate(proposalPage(approval))}
                    sx={{ mr: 'auto' }}>{t('review')}</Button>
                )}
                <Button color="error" disabled={busy === approval.id} onClick={() => void decide(approval, false)}>{t('reject')}</Button>
                <Button variant="contained" disabled={busy === approval.id} onClick={() => void decide(approval, true)}>{t('approve')}</Button>
              </Stack>
            </Box>
          </Stack>
        </Card>
      ))}
    </Stack>
  );
}
