/** Speech in the browser for the assistant (M3): recognition (Web Speech API) and reading out (speechSynthesis).
 *
 * Where the recognition runs is told, never guessed: Chrome (139+) and Firefox (160+) can run it on the device
 * (`processLocally`, `available()`, `install()`); otherwise the browser may send the voice to its maker's servers.
 * The owner's decision (M0, 2.): on the device when the language is available there; the cloud only after the user
 * said yes, told in the UI; where the browser cannot tell (Safari), as the cloud. */

export type RecognitionPlace = 'none' | 'local' | 'downloadable' | 'cloud' | 'unknown';

export interface RecognizedSpeech {
  /** The best transcript. */
  text: string;
  /** Its confidence (0–1; 0 when the browser gives none). */
  confidence: number;
  /** Other transcripts the browser offered (tips). */
  alternatives: string[];
}

type Availability = 'unavailable' | 'downloadable' | 'downloading' | 'available';
interface Alternative { transcript: string; confidence: number }
interface Result { isFinal: boolean; length: number; [index: number]: Alternative }
interface ResultEvent { resultIndex: number; results: { length: number; [index: number]: Result } }
interface Recognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  continuous: boolean;
  processLocally?: boolean;
  onresult: ((event: ResultEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
interface RecognitionClass {
  new (): Recognition;
  available?: (options: { langs: string[]; processLocally: boolean }) => Promise<Availability>;
  install?: (options: { langs: string[]; processLocally: boolean }) => Promise<boolean>;
}

function recognitionClass(): RecognitionClass | undefined {
  const scope = window as unknown as { SpeechRecognition?: RecognitionClass; webkitSpeechRecognition?: RecognitionClass };
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition;
}

/** BCP 47 language of the UI language. */
export const speechLanguage = (language: string) => (language === 'en' ? 'en-US' : 'hu-HU');

/** Where this browser can recognize the language: on the device, after a download, in the cloud, unknown, none. */
export async function recognitionPlace(lang: string): Promise<RecognitionPlace> {
  const Class = recognitionClass();
  if (!Class) return 'none';
  if (!Class.available) return 'unknown';  // Safari and older browsers: where it runs is not told
  try {
    const local = await Class.available({ langs: [lang], processLocally: true });
    if (local === 'available') return 'local';
    if (local === 'downloadable' || local === 'downloading') return 'downloadable';
    const cloud = await Class.available({ langs: [lang], processLocally: false });
    return cloud === 'unavailable' ? 'none' : 'cloud';
  } catch {
    return 'unknown';
  }
}

/** Downloads the on-device recognizer of the language (Chrome asks nothing more). */
export async function installLocal(lang: string): Promise<boolean> {
  const Class = recognitionClass();
  try { return !!(await Class?.install?.({ langs: [lang], processLocally: true })); } catch { return false; }
}

/** Listens once: interim text as it comes, then the final one (or nothing). Returns a stop function. */
export function listen(lang: string, local: boolean, handlers: {
  onInterim: (text: string) => void;
  onFinal: (speech: RecognizedSpeech) => void;
  onError: (code: string) => void;
  onEnd: () => void;
}): () => void {
  const Class = recognitionClass();
  if (!Class) {
    handlers.onError('not-supported');
    handlers.onEnd();
    return () => undefined;
  }
  const recognition = new Class();
  recognition.lang = lang;
  recognition.interimResults = true;
  recognition.maxAlternatives = 3;
  recognition.continuous = false;
  if (local) recognition.processLocally = true;
  let done = false;
  recognition.onresult = event => {
    for (let index = event.resultIndex; index < event.results.length; index++) {
      const result = event.results[index];
      if (!result.isFinal) {
        handlers.onInterim(result[0]?.transcript ?? '');
        continue;
      }
      const options = Array.from({ length: result.length }, (_, at) => result[at]).filter(Boolean);
      const best = options[0];
      if (!best || done) continue;
      done = true;
      handlers.onFinal({ text: best.transcript.trim(), confidence: best.confidence ?? 0,
        alternatives: options.slice(1).map(item => item.transcript.trim()).filter(item => item && item !== best.transcript.trim()) });
    }
  };
  recognition.onerror = event => handlers.onError(event.error);
  recognition.onend = handlers.onEnd;
  recognition.start();
  return () => recognition.stop();
}

/** The voices of a language (on this device and in the cloud). */
export function voicesFor(lang: string): SpeechSynthesisVoice[] {
  if (!('speechSynthesis' in window)) return [];
  const prefix = lang.slice(0, 2).toLowerCase();
  return window.speechSynthesis.getVoices().filter(voice => voice.lang.toLowerCase().startsWith(prefix));
}

/** The browser's voices, once it has loaded them: right after a page load the list is often still empty, and an
 * utterance without a voice is read with the system's default voice (an English one, whatever its language says). */
function loadedVoices(): Promise<SpeechSynthesisVoice[]> {
  const now = window.speechSynthesis.getVoices();
  if (now.length) return Promise.resolve(now);
  return new Promise(resolve => {
    const done = () => {
      window.speechSynthesis.removeEventListener('voiceschanged', done);
      window.clearTimeout(timer);
      resolve(window.speechSynthesis.getVoices());
    };
    const timer = window.setTimeout(done, 3000);
    window.speechSynthesis.addEventListener('voiceschanged', done);
  });
}

/** Kept while it is read (an utterance the page no longer holds may be cut off in Chrome). */
let reading: SpeechSynthesisUtterance | null = null;
let asked = 0;

/** Reads a text out with the chosen voice of its language (or the language's first one, a local one first); never with
 * a voice of another language: without one it is not read. Stops what was being read. */
export async function speak(text: string, lang: string, voiceName?: string) {
  if (!('speechSynthesis' in window) || !text.trim()) return;
  const mine = ++asked;
  window.speechSynthesis.cancel();
  const prefix = lang.slice(0, 2).toLowerCase();
  const voices = (await loadedVoices()).filter(voice => voice.lang.toLowerCase().startsWith(prefix));
  if (mine !== asked) return;  // a newer one came meanwhile
  const voice = voices.find(item => item.name === voiceName) ?? voices.find(item => item.localService) ?? voices[0];
  if (!voice) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = voice.lang;
  utterance.voice = voice;
  utterance.onend = () => { if (reading === utterance) reading = null; };
  reading = utterance;
  window.speechSynthesis.speak(utterance);
}

export function stopSpeaking() {
  asked += 1;
  reading = null;
  if ('speechSynthesis' in window) window.speechSynthesis.cancel();
}
