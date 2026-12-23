/** A broken integration rule: what to do in the user's words, the rule's own text below it. */
import { Alert, Typography } from '@mui/material';
import { useMessages } from '@george-home/shared-ui';
import { explainProblem } from './explain';
import { devtoolMessages } from './messages';

export function ProblemAlert({ problem }: { problem: string }) {
  const t = useMessages(devtoolMessages);
  return (
    <Alert severity="error">
      {explainProblem(t, problem)}
      <Typography variant="caption" component="div" color="text.secondary" mt={0.5}>{t('original')}: {problem}</Typography>
    </Alert>
  );
}
