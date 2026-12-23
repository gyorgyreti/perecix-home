import { Chip, Tooltip } from '@mui/material';
import MicOutlined from '@mui/icons-material/MicOutlined';
import MicOffOutlined from '@mui/icons-material/MicOffOutlined';
import { defineMessages, useMessages, type VoiceState } from '@george-home/shared-ui';

const messages = defineMessages({
  hu: {
    listening: 'Figyel', listeningHint: 'A központ mikrofonja figyel a „Hé, George”-ra. Felvétel nem marad meg.',
    checking: 'Hallom…', answering: 'Válaszol',
    unavailable: 'Mikrofon: nem elérhető', failed: 'Mikrofon: hiba',
    last: 'Utoljára: „{heard}” → {answer}',
    muted: 'Némítva', toMute: 'Kattints a némításhoz.', toUnmute: 'Némítva: a mikrofon nem figyel. Kattints a visszakapcsoláshoz.',
  },
  en: {
    listening: 'Listening', listeningHint: 'The central’s microphone listens for “Hé, George”. Nothing is recorded.',
    checking: 'Hearing…', answering: 'Answering',
    unavailable: 'Microphone: not available', failed: 'Microphone: error',
    last: 'Last: “{heard}” → {answer}',
    muted: 'Muted', toMute: 'Click to mute.', toUnmute: 'Muted: the microphone does not listen. Click to turn it back on.',
  },
});

/** Whether the central's microphone listens (every page, for everyone); an admin also sees what it heard last, and
 * why it does not listen when it cannot. */
export function VoiceIndicator({ voice, admin, onMute }: {
  voice: VoiceState | undefined; admin: boolean;
  /** Anyone signed in mutes it with a click, and turns it back on. */
  onMute?: (muted: boolean) => void;
}) {
  const t = useMessages(messages);
  if (!voice || voice.state === 'off' || voice.state === 'starting') return null;
  if (voice.state === 'muted') {
    return (
      <Tooltip title={t('toUnmute')}>
        <Chip size="small" variant="outlined" icon={<MicOffOutlined />} label={t('muted')} data-testid="voice-indicator"
          onClick={onMute ? () => onMute(false) : undefined} aria-label={`${t('muted')}. ${t('toUnmute')}`} />
      </Tooltip>
    );
  }
  if (voice.state === 'unsupported' || voice.state === 'failed') {
    return admin ? (
      <Tooltip title={voice.error ?? ''}>
        <Chip size="small" variant="outlined" color="warning" icon={<MicOffOutlined />}
          label={t(voice.state === 'failed' ? 'failed' : 'unavailable')} data-testid="voice-indicator" />
      </Tooltip>
    ) : null;
  }
  // From the wake word on: "Hearing…" while Whisper checks it (back to "Listening" when it was not "Hé, George").
  const busy = voice.state === 'checking' || voice.state === 'answering';
  const label = voice.state === 'checking' ? t('checking') : voice.state === 'answering' ? t('answering') : t('listening');
  const hint = [t('listeningHint'), admin && voice.heard ? t('last', { heard: voice.heard, answer: voice.answer ?? '…' }) : '',
    onMute ? t('toMute') : '']
    .filter(Boolean).join(' ');
  return (
    <Tooltip title={hint}>
      <Chip size="small" color={busy ? 'secondary' : 'default'} variant={busy ? 'filled' : 'outlined'}
        icon={<MicOutlined />} label={label} data-testid="voice-indicator"
        onClick={onMute ? () => onMute(true) : undefined} aria-label={`${label}. ${onMute ? t('toMute') : ''}`} />
    </Tooltip>
  );
}
