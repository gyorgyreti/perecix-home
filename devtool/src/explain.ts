/** The integration rules' own words (schema.py, catalog.py: English, for developers) in the user's language. */
import type { Translate } from '@george-home/shared-ui';
import type { devtoolMessages } from './messages';

type Key = keyof typeof devtoolMessages.hu;

const RULES: [RegExp, Key][] = [
  [/must be a list of ids/, 'err.ids'],
  [/unknown options/, 'err.options'],
  [/device class/, 'err.deviceClass'],
  [/id must be lower case/, 'err.id'],
  [/twice/, 'err.twice'],
  [/min|max|step|range/, 'err.range'],
];

export function explainProblem(t: Translate<Key>, problem: string) {
  return t(RULES.find(([pattern]) => pattern.test(problem))?.[1] ?? 'err.other');
}

export function explainRefusal(t: Translate<Key>, code: string) {
  const key = `refusal.${code}` as Key;
  return key in RULE_KEYS ? t(key) : t('refusal.other');
}

const RULE_KEYS: Record<string, true> = Object.fromEntries(
  ['invalid_value', 'unsupported', 'protocol_error', 'unreachable'].map(code => [`refusal.${code}`, true]));
