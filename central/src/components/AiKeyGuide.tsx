import OpenInNew from '@mui/icons-material/OpenInNew';
import { Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography, useMediaQuery, useTheme } from '@mui/material';
import { defineMessages, useMessages } from '@george-home/shared-ui';

const CONSOLE = 'https://platform.claude.com/';
const CLAUDE_KEYS = 'https://platform.claude.com/keys/api-keys';
const CLAUDE_BILLING = 'https://platform.claude.com/settings/billing';
const GITHUB_TOKEN = 'https://github.com/settings/personal-access-tokens/new';
const GITHUB_COPILOT = 'https://github.com/settings/copilot';
const OTHERS: Record<string, string> = {
  openai: 'https://platform.openai.com/api-keys',
  gemini: 'https://aistudio.google.com/apikey',
};

const messages = defineMessages({
  hu: {
    title: 'Hogyan kapok API-kulcsot a Claude-hoz?', titleOther: 'Hogyan kapok API-kulcsot ({app})?',
    intro: 'Az API-kulcsot a Claude Console-ban kéred. Ez külön fiók a claude.ai-tól: a Pro vagy Max előfizetés az API használatát nem fedezi, azt a Console-ban fizeted, annyit, amennyit használsz.',
    step1: 'Nyisd meg a Claude Console-t, és regisztrálj vagy lépj be.', step1Link: 'Claude Console megnyitása',
    step2: 'Tölts fel egyenleget: Spending & usage → Billing, ott Buy credits. Érdemes költési korlátot is beállítani (Spending & usage → Spend limits).', step2Link: 'Billing megnyitása',
    step3: 'Nyisd meg az API keys oldalt, és kattints a Create key gombra (ha egy ablak más utakat kínál: Continue with an API key).', step3Link: 'API keys megnyitása',
    step4: 'Add meg: név (pl. Perecix Home); Expires: amíg használni szeretnéd (ha lejár, a chat AI-ja leáll); Linked account: te magad (you); Scope: egy munkaterület, például Default.',
    scope: 'A Scope-nál munkaterületet válassz, ne Organizationt: a szervezetre szóló kulccsal a Perecix Home nem tudja hívni a Claude-ot.',
    step5: 'A kulcs csak egyszer látszik (sk-ant-… kezdetű): másold ki, illeszd be ide az API-kulcs mezőbe, majd nyomd meg a Kapcsolat ellenőrzése gombot.',
    safety: 'A kulcsot csak ide másold be. A Perecix Home titkosítva őrzi, és nem mutatja meg újra. Ha gyanús, a Console API keys oldalán bármikor letilthatod vagy törölheted, és új kulcsot kérhetsz.',
    otherIntro: 'A kulcsot a szolgáltató oldalán kéred; a használatot ott fizeted. Másold ki, illeszd be ide, majd nyomd meg a Kapcsolat ellenőrzése gombot.',
    otherLink: 'A kulcsok oldala ({app})', close: 'Bezárás',
    copilotTitle: 'Hogyan kapok tokent a GitHub Copilothoz?',
    copilotIntro: 'A Copilot a saját GitHub-fiókoddal és Copilot-előfizetéseddel megy (a Copilot Free is elég). Ehhez egy fine-grained személyes tokent adsz meg: a használat az előfizetésed keretéből fogy.',
    copilotStep1: 'Nyisd meg a GitHubon az új fine-grained token oldalát (Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token).', copilotStep1Link: 'Új token a GitHubon',
    copilotStep2: 'Token name: pl. Perecix Home; Expiration: amíg használni szeretnéd (ha lejár, a chat AI-ja leáll, és új tokent kell megadnod).',
    copilotStep3: 'Resource owner: a saját fiókod. Repository access: Public repositories (a Perecix Home-nak nem kell hozzáférés a repóidhoz).',
    copilotOwner: 'Szervezetet ne válassz Resource ownernek: a Copilot Requests jog csak a saját fiókodra szóló tokennél érhető el.',
    copilotStep4: 'Permissions: az Account fülön Add permissions → Copilot Requests. Más jog nem kell.',
    copilotStep5: 'Generate token. A token csak egyszer látszik (github_pat_… kezdetű): másold ki, illeszd be ide, majd nyomd meg a Kapcsolat ellenőrzése gombot.',
    copilotClassic: 'Klasszikus token (ghp_…) nem jó: a Copilot csak a fine-grained tokent fogadja el.',
    copilotSafety: 'A tokent csak ide másold be. A Perecix Home titkosítva őrzi, és nem mutatja meg újra. Ha gyanús, a GitHubon (Fine-grained tokens) bármikor visszavonhatod, és újat kérhetsz.',
    copilotPlanLink: 'A Copilot-előfizetésem', 
    safetyOther: 'A kulcsot csak ide másold be. A Perecix Home titkosítva őrzi, és nem mutatja meg újra. Ha gyanús, a szolgáltató kulcsoldalán bármikor törölheted, és új kulcsot kérhetsz.',
  },
  en: {
    title: 'How do I get an API key for Claude?', titleOther: 'How do I get an API key ({app})?',
    intro: 'You get the API key in the Claude Console. It is an account of its own, apart from claude.ai: a Pro or Max subscription does not cover using the API; you pay for that in the Console, as much as you use.',
    step1: 'Open the Claude Console, and sign up or sign in.', step1Link: 'Open the Claude Console',
    step2: 'Add credit: Spending & usage → Billing, then Buy credits. Setting a spend limit is worth it too (Spending & usage → Spend limits).', step2Link: 'Open Billing',
    step3: 'Open the API keys page and click Create key (if a window offers other ways first: Continue with an API key).', step3Link: 'Open API keys',
    step4: 'Fill in: a name (e.g. Perecix Home); Expires: as long as you want to use it (when it expires, the chat’s AI stops); Linked account: yourself (you); Scope: a workspace, for example Default.',
    scope: 'For Scope choose a workspace, not Organization: with an organization-wide key Perecix Home cannot call Claude.',
    step5: 'The key is shown only once (it starts with sk-ant-…): copy it, paste it here into the API key field, then press Check the connection.',
    safety: 'Paste the key here only. Perecix Home keeps it encrypted and never shows it again. If anything looks wrong, disable or delete it any time on the Console’s API keys page, and make a new one.',
    otherIntro: 'You get the key on the provider’s site, and pay for the use there. Copy it, paste it here, then press Check the connection.',
    otherLink: 'The keys page ({app})', close: 'Close',
    copilotTitle: 'How do I get a token for GitHub Copilot?',
    copilotIntro: 'Copilot works with your own GitHub account and Copilot plan (Copilot Free is enough). You give a fine-grained personal access token for it: the use counts against your plan.',
    copilotStep1: 'Open GitHub’s page for a new fine-grained token (Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token).', copilotStep1Link: 'New token on GitHub',
    copilotStep2: 'Token name: e.g. Perecix Home; Expiration: as long as you want to use it (when it expires, the chat’s AI stops and you give a new token).',
    copilotStep3: 'Resource owner: your own account. Repository access: Public repositories (Perecix Home needs no access to your repositories).',
    copilotOwner: 'Do not choose an organization as the Resource owner: the Copilot Requests permission exists only on tokens of your own account.',
    copilotStep4: 'Permissions: on the Account tab, Add permissions → Copilot Requests. No other permission is needed.',
    copilotStep5: 'Generate token. It is shown only once (it starts with github_pat_…): copy it, paste it here, then press Check the connection.',
    copilotClassic: 'A classic token (ghp_…) does not work: Copilot takes fine-grained tokens only.',
    copilotSafety: 'Paste the token here only. Perecix Home keeps it encrypted and never shows it again. If anything looks wrong, revoke it any time on GitHub (Fine-grained tokens) and make a new one.',
    copilotPlanLink: 'My Copilot plan', 
    safetyOther: 'Paste the key here only. Perecix Home keeps it encrypted and never shows it again. If anything looks wrong, delete it any time on the provider’s keys page, and make a new one.',
  },
});

function External({ href, children }: { href: string; children: string }) {
  return (
    <Button size="small" variant="outlined" href={href} target="_blank" rel="noopener noreferrer" endIcon={<OpenInNew fontSize="small" />}
      sx={{ mt: 0.75, alignSelf: 'flex-start' }}>{children}</Button>
  );
}

/** How to get an API key: step by step for Claude, a link and a line for the others. */
export function AiKeyGuide({ provider, label, onClose }: { provider: string; label: string; onClose: () => void }) {
  const t = useMessages(messages);
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const claude = provider === 'anthropic';
  const copilot = provider === 'copilot';
  const title = copilot ? t('copilotTitle') : claude ? t('title') : t('titleOther', { app: label });
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" fullScreen={phone} aria-label={title}>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent dividers data-testid="ai-key-guide">
        {copilot ? (
          <Stack gap={2}>
            <Typography variant="body2" color="text.secondary">{t('copilotIntro')}</Typography>
            <Stack component="ol" gap={1.75} sx={{ pl: 2.5, m: 0 }}>
              <li><Stack><Typography variant="body2">{t('copilotStep1')}</Typography><External href={GITHUB_TOKEN}>{t('copilotStep1Link')}</External></Stack></li>
              <li><Typography variant="body2">{t('copilotStep2')}</Typography></li>
              <li><Stack gap={1}><Typography variant="body2">{t('copilotStep3')}</Typography><Alert severity="warning">{t('copilotOwner')}</Alert></Stack></li>
              <li><Typography variant="body2">{t('copilotStep4')}</Typography></li>
              <li><Stack gap={1}><Typography variant="body2">{t('copilotStep5')}</Typography><Alert severity="warning">{t('copilotClassic')}</Alert></Stack></li>
            </Stack>
            <Alert severity="info">{t('copilotSafety')}</Alert>
            <External href={GITHUB_COPILOT}>{t('copilotPlanLink')}</External>
          </Stack>
        ) : claude ? (
          <Stack gap={2}>
            <Typography variant="body2" color="text.secondary">{t('intro')}</Typography>
            <Stack component="ol" gap={1.75} sx={{ pl: 2.5, m: 0 }}>
              <li><Stack><Typography variant="body2">{t('step1')}</Typography><External href={CONSOLE}>{t('step1Link')}</External></Stack></li>
              <li><Stack><Typography variant="body2">{t('step2')}</Typography><External href={CLAUDE_BILLING}>{t('step2Link')}</External></Stack></li>
              <li><Stack><Typography variant="body2">{t('step3')}</Typography><External href={CLAUDE_KEYS}>{t('step3Link')}</External></Stack></li>
              <li><Stack gap={1}><Typography variant="body2">{t('step4')}</Typography><Alert severity="warning">{t('scope')}</Alert></Stack></li>
              <li><Typography variant="body2">{t('step5')}</Typography></li>
            </Stack>
            <Alert severity="info">{t('safety')}</Alert>
          </Stack>
        ) : (
          <Stack gap={1.5}>
            <Typography variant="body2">{t('otherIntro')}</Typography>
            {OTHERS[provider] && <Box><External href={OTHERS[provider]}>{t('otherLink', { app: label })}</External></Box>}
            <Alert severity="info">{t('safetyOther')}</Alert>
          </Stack>
        )}
      </DialogContent>
      <DialogActions><Button variant="contained" onClick={onClose}>{t('close')}</Button></DialogActions>
    </Dialog>
  );
}
