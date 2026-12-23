import { Accordion, AccordionDetails, AccordionSummary, Box, Link, Typography } from '@mui/material';
import ExpandMore from '@mui/icons-material/ExpandMore';
import MenuBookOutlined from '@mui/icons-material/MenuBookOutlined';
import { useAccountText } from './accountUi';

const SECURITY_URL = 'https://myaccount.google.com/security';
const APP_PASSWORDS_URL = 'https://myaccount.google.com/apppasswords';

const STEPS = [
  { title: 'gmailStep1Title', text: 'gmailStep1Text', link: SECURITY_URL },
  { title: 'gmailStep2Title', text: 'gmailStep2Text', link: APP_PASSWORDS_URL },
  { title: 'gmailStep3Title', text: 'gmailStep3Text' },
  { title: 'gmailStep4Title', text: 'gmailStep4Text' },
  { title: 'gmailStep5Title', text: 'gmailStep5Text' },
  { title: 'gmailStep6Title', text: 'gmailStep6Text' },
] as const;

const PROBLEMS = ['gmailProblemAuth', 'gmailProblemMissing', 'gmailProblemWorkspace', 'gmailProblemLimit', 'gmailProblemRevoke'] as const;

/** Step-by-step guide to sending through Gmail with an app password. */
export function GmailGuide({ defaultExpanded }: { defaultExpanded: boolean }) {
  const { t } = useAccountText();
  return (
    <Accordion defaultExpanded={defaultExpanded} disableGutters variant="outlined"
      sx={{ borderRadius: 2, '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<ExpandMore />}>
        <MenuBookOutlined fontSize="small" color="primary" sx={{ mr: 1 }} />
        <Typography fontWeight={650}>{t('gmailGuideTitle')}</Typography>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="body2" color="text.secondary" mb={2}>{t('gmailGuideIntro')}</Typography>
        <Box component="ol" sx={{ m: 0, pl: 0, listStyle: 'none', display: 'grid', gap: 2 }}>
          {STEPS.map((step, index) => (
            <Box component="li" key={step.title} sx={{ display: 'flex', gap: 1.5 }}>
              <Box aria-hidden sx={{ width: 28, height: 28, flexShrink: 0, borderRadius: '50%', bgcolor: 'primary.main',
                color: 'primary.contrastText', display: 'grid', placeItems: 'center', fontWeight: 700, fontSize: 14 }}>
                {index + 1}
              </Box>
              <Box sx={{ minWidth: 0 }}>
                <Typography fontWeight={650}>{t(step.title)}</Typography>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-line' }}>{t(step.text)}</Typography>
                {'link' in step && (
                  <Link href={step.link} target="_blank" rel="noopener noreferrer" variant="body2" sx={{ wordBreak: 'break-all' }}>
                    {step.link.replace('https://', '')}
                  </Link>
                )}
              </Box>
            </Box>
          ))}
        </Box>
        <Typography fontWeight={650} mt={3} mb={1}>{t('gmailProblemsTitle')}</Typography>
        <Box component="ul" sx={{ m: 0, pl: 2.5, display: 'grid', gap: 1 }}>
          {PROBLEMS.map(key => <Typography component="li" variant="body2" key={key}>{t(key)}</Typography>)}
        </Box>
        <Typography variant="body2" color="text.secondary" mt={2}>{t('gmailSecurityNote')}</Typography>
      </AccordionDetails>
    </Accordion>
  );
}
