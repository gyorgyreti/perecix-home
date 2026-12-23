import Mic from '@mui/icons-material/Mic';
import MicNone from '@mui/icons-material/MicNone';
import { Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, IconButton, Radio, RadioGroup, Stack, Tooltip, Typography } from '@mui/material';
import { useCallback, useEffect, useRef, useState } from 'react';
import { defineMessages, useMessages } from '@george-home/shared-ui';
import { installLocal, listen, recognitionPlace, speechLanguage, voicesFor, type RecognitionPlace, type RecognizedSpeech } from '../speech';

const messages = defineMessages({
  hu: {
    mic: 'Beszéd', micStop: 'Elég, ennyi', listening: 'Hallgatlak…',
    cloudTitle: 'Beszédfelismerés a felhőben', cloudText: 'Magyarul ez a böngésző csak a felhőben ismeri fel a beszédet: amíg a mikrofon szól, a hangod a böngésző gyártójához (például a Google-hoz) megy, és szövegként jön vissza. A Perecix Home a hangot nem kapja meg, csak a szöveget. Engedélyezed ebben a böngészőben?',
    unknownTitle: 'Beszédfelismerés', unknownText: 'Ez a böngésző nem mondja meg, hol ismeri fel a beszédet: lehet, hogy a hangod a gyártójához megy. Engedélyezed ebben a böngészőben?',
    allow: 'Engedélyezem', cancel: 'Mégse',
    localTitle: 'Helyi beszédfelismerő', localText: 'Ehhez a nyelvhez a böngésző le tud tölteni egy beszédfelismerőt, és utána a gépeden ismeri fel a beszédet: a hangod nem megy ki. Letöltöd?',
    download: 'Letöltés', insteadCloud: 'Inkább a felhőben', downloading: 'Letöltés…',
    errors_not_allowed: 'A mikrofont a böngésző nem engedi: a címsor melletti lakatnál engedélyezheted.',
    errors_no_speech: 'Nem hallottam semmit.', errors_network: 'A felhős beszédfelismerés most nem érhető el.',
    errors_other: 'A beszédfelismerés nem sikerült ({code}).',
    voiceTitle: 'A felolvasás hangja', cloudVoice: 'felhős hang: a szöveg a böngésző gyártójához megy', close: 'Bezárás',
  },
  en: {
    mic: 'Speak', micStop: 'That’s it', listening: 'Listening…',
    cloudTitle: 'Speech recognition in the cloud', cloudText: 'This browser recognizes this language only in the cloud: while the microphone is on, your voice goes to the browser’s maker (e.g. Google) and comes back as text. Perecix Home gets only the text, never the voice. Allow it in this browser?',
    unknownTitle: 'Speech recognition', unknownText: 'This browser does not tell where it recognizes speech: your voice may go to its maker. Allow it in this browser?',
    allow: 'Allow', cancel: 'Cancel',
    localTitle: 'Speech recognizer on this device', localText: 'For this language the browser can download a speech recognizer and then recognize speech on your computer: your voice does not leave it. Download it?',
    download: 'Download', insteadCloud: 'Use the cloud instead', downloading: 'Downloading…',
    errors_not_allowed: 'The browser does not allow the microphone: allow it at the lock beside the address bar.',
    errors_no_speech: 'I did not hear anything.', errors_network: 'Cloud speech recognition is not available right now.',
    errors_other: 'Speech recognition did not work ({code}).',
    voiceTitle: 'The reading voice', cloudVoice: 'cloud voice: the text goes to the browser’s maker', close: 'Close',
  },
});

const CLOUD_KEY = 'george-home-speech-cloud';
const READ_KEY = 'george-home-speech-read';

/** Where a spoken message was recognized (shown beside it). */
/** Where a spoken sentence was recognized: this device, the cloud (the browser's), or the central's microphone. */
export type SpokenWhere = 'local' | 'cloud' | 'central';

/** Reading out the answers: on or off, and the voice (per browser). */
export function useReadOut(language: string) {
  const [settings, setSettings] = useState<{ on: boolean; voice?: string }>(() => {
    try { return JSON.parse(localStorage.getItem(READ_KEY) ?? 'null') ?? { on: false }; } catch { return { on: false }; }
  });
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const lang = speechLanguage(language);
  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const load = () => setVoices(voicesFor(lang));
    load();
    window.speechSynthesis.addEventListener?.('voiceschanged', load);
    return () => window.speechSynthesis.removeEventListener?.('voiceschanged', load);
  }, [lang]);
  const save = useCallback((next: { on: boolean; voice?: string }) => {
    setSettings(next);
    try { localStorage.setItem(READ_KEY, JSON.stringify(next)); } catch { /* the setting lasts as long as the page */ }
  }, []);
  return { ...settings, voices, available: 'speechSynthesis' in window && voices.length > 0, save, lang };
}

/** The voice picker (only when the language has more than one voice); a cloud voice is marked. */
export function VoicePicker({ voices, voice, onChoose, onClose }: {
  voices: SpeechSynthesisVoice[]; voice?: string; onChoose: (name: string) => void; onClose: () => void;
}) {
  const t = useMessages(messages);
  const chosen = voice ?? voices.find(item => item.localService)?.name ?? voices[0]?.name;
  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth aria-label={t('voiceTitle')}>
      <DialogTitle>{t('voiceTitle')}</DialogTitle>
      <DialogContent dividers>
        <RadioGroup value={chosen ?? ''} onChange={event => onChoose(event.target.value)} data-testid="assistant-voices">
          {voices.map(item => (
            <FormControlLabel key={item.name} value={item.name} control={<Radio size="small" />} label={(
              <Box>
                <Typography variant="body2">{item.name}</Typography>
                {!item.localService && <Typography variant="caption" color="warning.main">{t('cloudVoice')}</Typography>}
              </Box>
            )} />
          ))}
        </RadioGroup>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>{t('close')}</Button></DialogActions>
    </Dialog>
  );
}

/** Forgets the user's yes to cloud recognition in this browser. */
export function forgetCloudConsent() {
  try { localStorage.removeItem(CLOUD_KEY); } catch { /* nothing kept */ }
}

export function cloudConsentGiven() {
  try { return localStorage.getItem(CLOUD_KEY) === 'yes'; } catch { return false; }
}

/** The microphone button: asks where needed (cloud: the user's yes; a downloadable recognizer: offered), listens,
 * shows the interim text through `onInterim`, and hands the final speech over with where it was recognized. */
export function MicButton({ language, disabled, onInterim, onSpeech, onError }: {
  language: string; disabled: boolean;
  onInterim: (text: string) => void;
  onSpeech: (speech: RecognizedSpeech, where: SpokenWhere) => void;
  onError: (text: string) => void;
}) {
  const t = useMessages(messages);
  const lang = speechLanguage(language);
  const [place, setPlace] = useState<RecognitionPlace>('none');
  const [asking, setAsking] = useState<'cloud' | 'unknown' | 'local' | null>(null);
  const [installing, setInstalling] = useState(false);
  const [listening, setListening] = useState(false);
  const stop = useRef<(() => void) | null>(null);

  useEffect(() => {
    let active = true;
    void recognitionPlace(lang).then(found => { if (active) setPlace(found); });
    return () => { active = false; stop.current?.(); };
  }, [lang]);

  const start = useCallback((local: boolean) => {
    setListening(true);
    onInterim('');
    stop.current = listen(lang, local, {
      onInterim,
      onFinal: speech => onSpeech(speech, local ? 'local' : 'cloud'),
      onError: code => {
        if (code === 'aborted') return;
        const known = code === 'not-allowed' || code === 'service-not-allowed' ? 'errors_not_allowed'
          : code === 'no-speech' ? 'errors_no_speech' : code === 'network' ? 'errors_network' : null;
        onError(known ? t(known) : t('errors_other', { code }));
      },
      onEnd: () => { setListening(false); stop.current = null; onInterim(''); },
    });
  }, [lang, onInterim, onSpeech, onError, t]);

  if (place === 'none') return null;

  function press() {
    if (listening) { stop.current?.(); return; }
    if (place === 'local') return start(true);
    if (place === 'downloadable') return setAsking('local');
    if (cloudConsentGiven()) return start(false);
    setAsking(place === 'cloud' ? 'cloud' : 'unknown');
  }

  async function download() {
    setInstalling(true);
    const ok = await installLocal(lang);
    setInstalling(false);
    setAsking(null);
    if (ok) { setPlace('local'); start(true); } else onError(t('errors_other', { code: 'install' }));
  }

  function allowCloud() {
    try { localStorage.setItem(CLOUD_KEY, 'yes'); } catch { /* asked again next time */ }
    setAsking(null);
    start(false);
  }

  return (
    <>
      <Tooltip title={listening ? t('micStop') : t('mic')}>
        <span>
          <IconButton size="small" color={listening ? 'error' : 'default'} aria-label={listening ? t('micStop') : t('mic')}
            disabled={disabled && !listening} onClick={press} data-testid="assistant-mic"
            sx={listening ? { animation: 'gh-pulse 1.2s ease-in-out infinite', '@keyframes gh-pulse': { '50%': { opacity: 0.45 } } } : undefined}>
            {listening ? <Mic fontSize="small" /> : <MicNone fontSize="small" />}
          </IconButton>
        </span>
      </Tooltip>
      {asking && (
        <Dialog open onClose={() => setAsking(null)} maxWidth="xs" fullWidth
          aria-label={asking === 'local' ? t('localTitle') : asking === 'cloud' ? t('cloudTitle') : t('unknownTitle')}>
          <DialogTitle>{asking === 'local' ? t('localTitle') : asking === 'cloud' ? t('cloudTitle') : t('unknownTitle')}</DialogTitle>
          <DialogContent dividers>
            {asking === 'local' ? <Typography variant="body2">{t('localText')}</Typography>
              : <Alert severity="info" data-testid="assistant-speech-consent">{asking === 'cloud' ? t('cloudText') : t('unknownText')}</Alert>}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAsking(null)}>{t('cancel')}</Button>
            {asking === 'local' ? (
              <Stack direction="row" gap={1}>
                <Button onClick={() => (cloudConsentGiven() ? (setAsking(null), start(false)) : setAsking('cloud'))}>{t('insteadCloud')}</Button>
                <Button variant="contained" disabled={installing} onClick={() => void download()}
                  startIcon={installing ? <CircularProgress size={14} /> : undefined}>{installing ? t('downloading') : t('download')}</Button>
              </Stack>
            ) : <Button variant="contained" onClick={allowCloud} data-testid="assistant-speech-allow">{t('allow')}</Button>}
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

export { messages as voiceMessages };
