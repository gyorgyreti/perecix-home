import AutoAwesome from '@mui/icons-material/AutoAwesome';
import CheckCircleOutline from '@mui/icons-material/CheckCircleOutline';
import HourglassEmpty from '@mui/icons-material/HourglassEmpty';
import Close from '@mui/icons-material/Close';
import ErrorOutline from '@mui/icons-material/ErrorOutline';
import ForumOutlined from '@mui/icons-material/ForumOutlined';
import MoreVert from '@mui/icons-material/MoreVert';
import OpenInNew from '@mui/icons-material/OpenInNew';
import Send from '@mui/icons-material/Send';
import { Box, Button, Chip, CircularProgress, Divider, Fab, IconButton, InputBase, Link, ListItemIcon, Menu, MenuItem, Paper, Stack, Tooltip, Typography, useMediaQuery, useTheme } from '@mui/material';
import Check from '@mui/icons-material/Check';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, defineMessages, useI18n, useMessages } from '@george-home/shared-ui';
import type { AiActivityEvent, AiChatAction, AiChatMode, AiChatSettings, AssistAnswer, AssistSuggestions, CentralApi, VoiceTurn } from '../data/api';
import { AiChatSetup } from './AiChatSetup';
import { cloudConsentGiven, forgetCloudConsent, MicButton, useReadOut, VoicePicker, type SpokenWhere } from './AssistantVoice';
import MicNone from '@mui/icons-material/MicNone';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import { speak, stopSpeaking, type RecognizedSpeech } from '../speech';

const messages = defineMessages({
  hu: {
    open: 'Asszisztens megnyitása',
    title: 'Asszisztens',
    close: 'Bezárás',
    menu: 'Asszisztens menü',
    help: 'Mit tudsz?',
    answering: 'Válaszol…', clear: 'Előzmények törlése', forgetOne: 'Ennek és a válaszának törlése (az AI elfelejti a beszélgetést)',
    placeholder: 'Üzenet az asszisztensnek',
    send: 'Küldés',
    welcome: 'Írd le, mit csináljak, vagy kérdezz. Az eszközöket a nevükön, a helyiségeket a címkéjükön ismerem.',
    suggestions: 'Javaslatok',
    openDevice: '{name} megnyitása',
    failed: 'Nem sikerült: {name}',
    unreachable: 'Most nem érem el a központot. Próbáld újra egy kicsit később.',
    unavailable: 'Az asszisztens ezen a központon nem érhető el (hiányzik egy csomagja).',
    error: 'Ezt most nem tudtam megválaszolni.',
    you: 'Te',
    readOut: 'Felolvasás', readVoice: 'A felolvasás hangja…', forgetCloud: 'Felhős beszédfelismerés engedélyének visszavonása',
    spokenLocal: 'kimondva {time} · ezen a gépen felismerve', spokenCloud: 'kimondva {time} · a felhőben felismerve',
    spokenCentral: 'kimondva {time} · a központ mikrofonján („Hé, Perec”)', spokenSatellite: 'kimondva {time} · hangszatellit: {name}',
    uncertain: 'Jól értettem? Javítsd, vagy küldd el.', listeningNow: 'Hallgatlak…',
    ai: 'AI', aiMenu: 'Saját AI a chatben', aiOff: 'Ki', aiFallback: 'Csak ha az asszisztens nem érti', aiAll: 'Minden üzenetet az AI kap',
    aiSetup: 'AI beállításai…', aiConnect: 'Saját AI csatlakoztatása', aiOutgoing: 'Amit az AI kap, a szolgáltatójához megy.',
    aiReplied: '{provider} válaszolt', localReplied: 'Az asszisztens válaszolt (AI nélkül)', aiEmpty: 'Az AI nem adott szöveges választ.',
    simulated: 'szimulált', status_sent: 'elküldve', status_waiting: 'jóváhagyásra vár: a kártyán hagyhatod jóvá', status_denied: 'nem engedett', status_failed: 'nem sikerült',
    event_sent: 'elküldve', event_pending: 'jóváhagyásra vár', event_approved: 'jóváhagyva', event_rejected: 'elutasítva', event_denied: 'nem engedett',
    ai_not_configured: 'Az AI még nincs beállítva.', ai_disconnected: 'Az AI-kapcsolat le van tiltva (Saját AI): mentsd újra a beállítását.',
    ai_stopped: 'A vészleállító be van kapcsolva: az AI most nem dolgozhat.', ai_key_invalid: 'A szolgáltató nem fogadta el a kulcsot.',
    ai_model_unknown: 'A szolgáltató nem ismeri ezt a modellt.', ai_busy: 'Az AI szolgáltatója most túlterhelt, próbáld újra kicsit később.',
    ai_provider_down: 'Az AI szolgáltatója most nem működik.', ai_unreachable: 'Most nem érem el az AI-t.',
    ai_refused_request: 'Az AI szolgáltatója elutasította a kérést.', ai_declined: 'Az AI ezt nem válaszolta meg.',
    ai_too_long: 'Az AI válasza túl hosszú lett volna.', ai_key_workspace: 'A Claude-kulcs a teljes szervezetre szól: az AI beállításainál cseréld egy munkaterületre szólóra.',
    ai_key_classic: 'A Copilothoz fine-grained GitHub-token kell (github_pat_…): az AI beállításainál cseréld.', ai_preparing: 'A Copilot még készül a központon: kicsit később kérdezz újra.', ai_plugin_off: 'A GitHub Copilot bővítmény nincs bekapcsolva: egy admin kapcsolhatja be (Admin → Bővítmények).',
    ai_unsupported_machine: 'Ezen a központon a Copilot nem futhat: válassz másik AI-t a beállításoknál.', ai_no_subscription: 'Ehhez a GitHub-fiókhoz nincs Copilot-előfizetés, vagy a tokennek nincs „Copilot Requests” joga.',
    ai_runtime_failed: 'A Copilot letöltése nem sikerült: az AI beállításainál próbáld újra.',
  },
  en: {
    open: 'Open the assistant',
    title: 'Assistant',
    close: 'Close',
    menu: 'Assistant menu',
    help: 'What can you do?',
    answering: 'Answering…', clear: 'Clear the history', forgetOne: 'Delete this and its answer (the AI forgets the conversation)',
    placeholder: 'Message the assistant',
    send: 'Send',
    welcome: 'Tell me what to do, or ask. I know devices by their names and rooms by their tags.',
    suggestions: 'Suggestions',
    openDevice: 'Open {name}',
    failed: 'Did not work: {name}',
    unreachable: 'I cannot reach the central right now. Try again a little later.',
    unavailable: 'The assistant is not available on this central (a package of it is missing).',
    error: 'I could not answer this one.',
    you: 'You',
    readOut: 'Read answers out', readVoice: 'The reading voice…', forgetCloud: 'Withdraw the yes to cloud speech recognition',
    spokenLocal: 'spoken {time} · recognized on this device', spokenCloud: 'spoken {time} · recognized in the cloud',
    spokenCentral: 'spoken {time} · on the central’s microphone (“Hé, Perec”)', spokenSatellite: 'spoken {time} · voice satellite: {name}',
    uncertain: 'Did I get it right? Correct it, or send it.', listeningNow: 'Listening…',
    ai: 'AI', aiMenu: 'Your own AI in the chat', aiOff: 'Off', aiFallback: 'Only when the assistant does not understand', aiAll: 'Every message goes to the AI',
    aiSetup: 'AI settings…', aiConnect: 'Connect your own AI', aiOutgoing: 'What the AI gets goes to its provider.',
    aiReplied: '{provider} answered', localReplied: 'The assistant answered (without AI)', aiEmpty: 'The AI gave no text answer.',
    simulated: 'simulated', status_sent: 'sent', status_waiting: 'waits for approval: approve it on the card', status_denied: 'not allowed', status_failed: 'did not work',
    event_sent: 'sent', event_pending: 'waits for approval', event_approved: 'approved', event_rejected: 'rejected', event_denied: 'not allowed',
    ai_not_configured: 'The AI is not set up yet.', ai_disconnected: 'The AI connection is disconnected (Your own AI): save its settings again.',
    ai_stopped: 'The emergency stop is on: the AI cannot act now.', ai_key_invalid: 'The provider did not accept the key.',
    ai_model_unknown: 'The provider does not know this model.', ai_busy: 'The AI’s provider is overloaded, try again a little later.',
    ai_provider_down: 'The AI’s provider is not working now.', ai_unreachable: 'I cannot reach the AI right now.',
    ai_refused_request: 'The AI’s provider refused the request.', ai_declined: 'The AI did not answer this one.',
    ai_too_long: 'The AI’s answer would have been too long.', ai_key_workspace: 'The Claude key is for the whole organization: in the AI settings replace it with one for a workspace.',
    ai_key_classic: 'Copilot needs a fine-grained GitHub token (github_pat_…): replace it in the AI settings.', ai_preparing: 'Copilot is still being prepared on the central: ask again a little later.', ai_plugin_off: 'The GitHub Copilot plugin is not turned on: an admin can turn it on (Admin → Plugins).',
    ai_unsupported_machine: 'Copilot cannot run on this central: choose another AI in the settings.', ai_no_subscription: 'This GitHub account has no Copilot plan, or the token lacks the “Copilot Requests” permission.',
    ai_runtime_failed: 'Copilot could not be downloaded: try again in the AI settings.',
  },
});

const AI_ERRORS = ['ai_not_configured', 'ai_disconnected', 'ai_stopped', 'ai_key_invalid', 'ai_model_unknown', 'ai_busy',
  'ai_provider_down', 'ai_unreachable', 'ai_refused_request', 'ai_declined', 'ai_too_long', 'ai_key_workspace', 'ai_key_classic',
  'ai_preparing', 'ai_plugin_off', 'ai_unsupported_machine', 'ai_no_subscription', 'ai_runtime_failed'] as const;
const ACTIVITY_EVERY = 8000;

type Message =
  | { id: string; from: 'me'; text: string; spoken?: { where: SpokenWhere; at: number; satellite?: string }; turn?: string }
  | { id: string; from: 'assistant'; text: string; answer?: AssistAnswer; local?: boolean }
  | { id: string; from: 'ai'; text: string; provider: string; actions: AiChatAction[]; failed?: boolean }
  | { id: string; from: 'event'; text: string; ok: boolean }
  /** A spoken command still being answered: "answering…", replaced by its answer. */
  | { id: string; from: 'pending'; text: string; turn: string };

const HISTORY = 60;
const storageKey = (userId: string) => `george-home-assistant:${userId}`;

type History = { messages: Message[]; conversation?: string; aiConversation?: string; activitySince?: number; voiceSince?: number;
  /** When the conversations were deleted (here, or by an admin: the central says when). */
  clearedAt?: number };

function loadHistory(userId: string): History {
  try {
    const raw = JSON.parse(localStorage.getItem(storageKey(userId)) ?? 'null') as History | null;
    return { messages: Array.isArray(raw?.messages) ? raw.messages.slice(-HISTORY) : [], conversation: raw?.conversation,
      aiConversation: raw?.aiConversation, activitySince: raw?.activitySince, voiceSince: raw?.voiceSince, clearedAt: raw?.clearedAt };
  } catch {
    return { messages: [] };
  }
}

/** Lower case without accents: "Lámpát" and "lampat" compare alike while typing. */
function plain(text: string) {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/** Suggestions for what is typed: every typed word starts a word of the sentence (in order of the sentences). */
export function matchingSuggestions(suggestions: string[], typed: string, count = 5): string[] {
  const words = plain(typed).split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return suggestions.filter(sentence => {
    const own = plain(sentence).split(/\s+/);
    return words.every(word => own.some(part => part.startsWith(word))) && plain(sentence) !== plain(typed.trim());
  }).slice(0, count);
}

let counter = 0;
const nextId = () => `${Date.now()}-${++counter}`;

/** The assistant in the bottom-right corner: a round button, behind it a chat window (full screen on a phone). */
export function AssistantWidget({ api, userId, onNavigate, onOpenChange, wokeAt }: {
  api: CentralApi; userId: string; onNavigate: (hash: string) => void;
  /** When "Hé, Perec" was last confirmed on the central's microphone for this user: the window opens. */
  wokeAt?: number | null;
  /** Told when the window opens or closes (the approval cards make room for it). */
  onOpenChange?: (open: boolean) => void;
}) {
  const t = useMessages(messages);
  const { language } = useI18n();
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const [open, setOpen] = useState(false);
  // "Hé, Perec" (confirmed) opens the window, where the spoken command and its answer come.
  const seenWake = useRef(wokeAt ?? 0);
  useEffect(() => {
    if (wokeAt && wokeAt > seenWake.current) {
      seenWake.current = wokeAt;
      setOpen(true);
    }
  }, [wokeAt]);
  const [history, setHistory] = useState(() => loadHistory(userId));
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [offered, setOffered] = useState<AssistSuggestions>({ suggestions: [], examples: [] });
  const [menu, setMenu] = useState<HTMLElement | null>(null);
  const [aiMenu, setAiMenu] = useState<HTMLElement | null>(null);
  const [chat, setChat] = useState<AiChatSettings>();
  const [setup, setSetup] = useState(false);
  const readOut = useReadOut(language);
  const [interim, setInterim] = useState('');
  const [uncertain, setUncertain] = useState<{ alternatives: string[]; where: SpokenWhere } | null>(null);
  const [voiceError, setVoiceError] = useState('');
  const [picking, setPicking] = useState(false);
  const aiReady = !!chat?.configured && chat.connected;
  const aiMode: AiChatMode = aiReady ? chat.mode : 'off';
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => setHistory(loadHistory(userId)), [userId]);
  useEffect(() => onOpenChange?.(open), [open, onOpenChange]);
  useEffect(() => { if (!open) stopSpeaking(); }, [open]);
  useEffect(() => {
    try { localStorage.setItem(storageKey(userId), JSON.stringify({ ...history, messages: history.messages.slice(-HISTORY) })); }
    catch { /* storage unavailable: the history lasts as long as the page */ }
  }, [history, userId]);
  // The home's own sentences: fetched when the window opens (the devices may have changed since).
  useEffect(() => {
    if (!open || !api.assistSuggestions) return;
    let active = true;
    api.assistSuggestions(language === 'en' ? 'en' : 'hu').then(found => { if (active) setOffered(found); }).catch(() => undefined);
    return () => { active = false; };
  }, [open, api, language]);
  // The user's own AI in the chat: its settings when the window opens.
  useEffect(() => {
    if (!open || !api.getAiChat) return;
    api.getAiChat().then(setChat, () => undefined);
  }, [open, api]);
  // What was said on the central's microphone ("Hé, Perec") and its answers: the same conversation, here too.
  useEffect(() => {
    if (!open || !api.getVoiceTurns) return;
    let active = true;
    const look = () => {
      const since = history.voiceSince ?? Date.now() / 1000 - 3600;
      api.getVoiceTurns!(since).then(({ turns: found, cleared_at: clearedAt }) => {
        if (!active) return;
        // Deleted (by the user elsewhere, or by an admin): this browser's copy goes too.
        if (clearedAt && clearedAt > (history.clearedAt ?? 0)) {
          setHistory(current => ({ messages: [], activitySince: current.activitySince, voiceSince: clearedAt, clearedAt }));
          return;
        }
        if (!found.length) return;
        const replyOf = (turn: VoiceTurn): Message => turn.pending
          ? { id: nextId(), from: 'pending', text: '', turn: turn.id }
          : turn.by === 'ai'
            ? { id: nextId(), from: 'ai', text: turn.answer ?? '', provider: turn.provider ?? 'AI', actions: turn.actions ?? [] }
            : { id: nextId(), from: 'assistant', text: turn.answer ?? '', ...(turn.answer_detail ? { answer: turn.answer_detail } : {}) };
        const answered = [...found].reverse().find(turn => !turn.pending && !turn.satellite);  // a satellite's conversation is its room's own
        setHistory(current => {
          let messages = [...current.messages];
          for (const turn of found) {
            const waiting = messages.findIndex(item => item.from === 'pending' && item.turn === turn.id);
            if (waiting >= 0) {  // asked before, answered now: its answer in place of "answering…"
              if (!turn.pending) messages[waiting] = replyOf(turn);
            } else if (!messages.some(item => item.from === 'me' && item.turn === turn.id)) {
              messages = [...messages, { id: nextId(), from: 'me', text: turn.heard, spoken: { where: 'central', at: turn.at * 1000, satellite: turn.satellite?.name }, turn: turn.id },
                replyOf(turn)];
            }
          }
          return { ...current, voiceSince: Math.max(...found.map(turn => turn.updated ?? turn.at)) + 0.001,
            conversation: answered?.conversation ?? current.conversation,
            aiConversation: answered?.ai_conversation ?? current.aiConversation, messages };
        });
      }, () => undefined);
    };
    look();
    // Quicker while a spoken command is being answered.
    const timer = window.setInterval(look, history.messages.some(item => item.from === 'pending') ? 1500 : 4000);
    return () => { active = false; window.clearInterval(timer); };
  }, [open, api, history.voiceSince, history.clearedAt, history.messages]);

  /** One sentence of the user's and what answered it (up to the next one of theirs) go; and whatever the central or
   * the AI may remember of it (its spoken copy; the AI's conversation). */
  function forgetOne(message: Message) {
    setHistory(current => {
      const start = current.messages.findIndex(item => item.id === message.id);
      if (start < 0) return current;
      let end = start + 1;
      while (end < current.messages.length && current.messages[end].from !== 'me') end += 1;
      const gone = new Set(current.messages.slice(start, end).filter(item => item.from !== 'event').map(item => item.id));
      return { ...current, aiConversation: undefined, messages: current.messages.filter(item => !gone.has(item.id)) };
    });
    void api.forgetAssistant?.({ one: true, turnId: message.from === 'me' ? message.turn : undefined }).catch(() => undefined);
  }

  function forgetAll() {
    const now = Date.now() / 1000;
    setHistory(current => ({ messages: [], activitySince: current.activitySince, voiceSince: now, clearedAt: now + 1 }));
    void api.forgetAssistant?.({}).catch(() => undefined);
  }
  // What the user's AI connections (the Claude app, …) did: shown here as events (not the chat's own steps).
  useEffect(() => {
    if (!open || !api.getAiActivity) return;
    let active = true;
    const look = () => {
      const since = history.activitySince ?? Date.now() / 1000 - 86400;
      api.getAiActivity!(since).then(found => {
        if (!active || !found.length) return;
        const shown = found.filter(item => item.details.token && item.details.token !== chat?.connection_name).map(item => event(item));
        setHistory(current => ({ ...current, activitySince: Math.max(...found.map(item => item.at)) + 0.001,
          messages: shown.length ? [...current.messages, ...shown] : current.messages }));
      }, () => undefined);
    };
    look();
    const timer = window.setInterval(look, ACTIVITY_EVERY);
    return () => { active = false; window.clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, api, chat?.connection_name, history.activitySince]);
  useEffect(() => {
    if (open) {
      list.current?.scrollTo({ top: list.current.scrollHeight });
      input.current?.focus();
    }
  }, [open, history.messages.length]);

  const shown = useMemo(() => matchingSuggestions(offered.suggestions.map(item => item.text), text), [offered, text]);

  function event(item: AiActivityEvent): Message {
    const about = item.device_name ?? (item.details.scene as string | undefined) ?? (item.details.automation as string | undefined) ?? '';
    return { id: `event-${item.id}`, from: 'event', ok: item.ok && item.action !== 'denied' && item.action !== 'rejected',
      text: `${item.details.token} → ${about}${about ? ': ' : ''}${t(`event_${item.action}`)}` };
  }

  /** The user's own AI answers (its text, and what it did); an error is told in its place. */
  async function askAi(sentence: string): Promise<Message> {
    try {
      const answer = await api.askAiChat!(sentence, language === 'en' ? 'en' : 'hu', history.aiConversation);
      setHistory(current => ({ ...current, aiConversation: answer.conversation_id }));
      return { id: nextId(), from: 'ai', text: answer.text || t('aiEmpty'), provider: answer.provider, actions: answer.actions };
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : undefined;
      const known = AI_ERRORS.find(item => item === code);
      if (code === 'ai_disconnected' || code === 'ai_not_configured') void api.getAiChat?.().then(setChat, () => undefined);
      return { id: nextId(), from: 'ai', text: known ? t(known) : t('unreachable'), provider: chat?.providers[chat.provider ?? '']?.label ?? t('ai'),
        actions: [], failed: true };
    }
  }

  /** An answer shown: read out too when the user turned it on. */
  function answered(reply: string) {
    if (readOut.on) void speak(reply, readOut.lang, readOut.voice);
  }

  async function ask(request: { text?: string; choice?: string }, said?: string, spoken?: SpokenWhere) {
    if (!api.assist || busy) return;
    setVoiceError('');
    const mine: Message[] = said ? [{ id: nextId(), from: 'me', text: said, ...(spoken ? { spoken: { where: spoken, at: Date.now() } } : {}) }] : [];
    setHistory(current => ({ ...current, messages: [...current.messages, ...mine] }));
    setBusy(true);
    try {
      if (aiMode === 'all' && request.text && api.askAiChat) {
        const reply = await askAi(request.text);
        setHistory(current => ({ ...current, messages: [...current.messages, reply] }));
        answered(reply.text);
        return;
      }
      const answer = await api.assist({ ...request, language: language === 'en' ? 'en' : 'hu', conversation_id: history.conversation });
      if (aiMode === 'fallback' && request.text && answer.understood === false && api.askAiChat) {
        // Not understood by the assistant: the user's AI gets it instead.
        const reply = await askAi(request.text);
        setHistory(current => ({ ...current, conversation: answer.conversation_id, messages: [...current.messages, reply] }));
        answered(reply.text);
        return;
      }
      setHistory(current => ({ ...current, conversation: answer.conversation_id,
        messages: [...current.messages, { id: nextId(), from: 'assistant', text: answer.text, answer, local: aiMode !== 'off' }] }));
      answered(answer.text);
    } catch (reason) {
      const code = reason instanceof ApiError ? reason.code : undefined;
      const status = reason instanceof ApiError ? reason.status : 0;
      const reply = code === 'assistant_unavailable' ? t('unavailable') : status >= 500 || !status ? t('unreachable') : t('error');
      setHistory(current => ({ ...current, messages: [...current.messages, { id: nextId(), from: 'assistant', text: reply }] }));
    } finally {
      setBusy(false);
    }
  }

  function say(sentence: string, spoken?: SpokenWhere) {
    const trimmed = sentence.trim();
    if (!trimmed || busy) return;
    setText('');
    const where = spoken ?? uncertain?.where;
    setUncertain(null);
    void ask({ text: trimmed }, trimmed, where);
  }

  /** What was said: sent at once when the browser is sure; otherwise put in the box to check (with its tips). */
  function heard(speech: RecognizedSpeech, where: SpokenWhere) {
    if (!speech.text) return;
    if (speech.confidence > 0 && speech.confidence < 0.75) {
      setText(speech.text.slice(0, 300));
      setUncertain({ alternatives: speech.alternatives.slice(0, 3), where });
      input.current?.focus();
      return;
    }
    say(speech.text.slice(0, 300), where);
  }

  function choose(choice: { id: string; label: string }) {
    if (choice.id.startsWith('say:')) return say(choice.id.slice(4));
    void ask({ choice: choice.id }, choice.label);
  }

  function goTo(controller: string, deviceId: string) {
    onNavigate(`#/eszkoz/${encodeURIComponent(controller)}/${encodeURIComponent(deviceId)}`);
    if (phone) setOpen(false);
  }

  const last = history.messages[history.messages.length - 1];
  const quick = [t('help'), ...offered.examples.slice(0, 2)];

  if (!open) {
    return (
      <Tooltip title={t('open')} placement="left">
        <Fab color="primary" aria-label={t('open')} data-testid="assistant-open" onClick={() => setOpen(true)}
          sx={{ position: 'fixed', right: phone ? 16 : 24, zIndex: theme.zIndex.speedDial,
            // On a phone above the bottom navigation bar.
            bottom: phone ? 'calc(72px + env(safe-area-inset-bottom))' : 24 }}>
          <ForumOutlined />
        </Fab>
      </Tooltip>
    );
  }

  return (
    <Paper elevation={8} role="dialog" aria-label={t('title')} data-testid="assistant-window" sx={{
      position: 'fixed', zIndex: theme.zIndex.modal, display: 'flex', flexDirection: 'column', overflow: 'hidden',
      ...(phone ? { inset: 0, borderRadius: 0 } : { right: 24, bottom: 24, width: 400, height: 620, maxHeight: 'calc(100vh - 48px)', borderRadius: 3 }),
    }}>
      <Stack direction="row" alignItems="center" gap={1} sx={{ px: 2, py: 1.25, borderBottom: 1, borderColor: 'divider' }}>
        <ForumOutlined color="primary" fontSize="small" />
        <Typography variant="subtitle1" fontWeight={600} sx={{ flex: 1 }}>{t('title')}</Typography>
        <IconButton size="small" aria-label={t('menu')} onClick={event => setMenu(event.currentTarget)}><MoreVert fontSize="small" /></IconButton>
        <IconButton size="small" aria-label={t('close')} data-testid="assistant-close" onClick={() => setOpen(false)}><Close fontSize="small" /></IconButton>
        <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
          <MenuItem onClick={() => { setMenu(null); say(t('help')); }}>{t('help')}</MenuItem>
          {api.getAiChat && <MenuItem onClick={() => { setMenu(null); setSetup(true); }}>{aiReady ? t('aiSetup') : t('aiConnect')}</MenuItem>}
          {readOut.available && (
            <MenuItem onClick={() => { setMenu(null); if (readOut.on) stopSpeaking(); readOut.save({ on: !readOut.on, voice: readOut.voice }); }} data-testid="assistant-read-toggle">
              <ListItemIcon>{readOut.on ? <Check fontSize="small" /> : null}</ListItemIcon>{t('readOut')}
            </MenuItem>
          )}
          {readOut.voices.length > 1 && <MenuItem onClick={() => { setMenu(null); setPicking(true); }}>{t('readVoice')}</MenuItem>}
          {cloudConsentGiven() && <MenuItem onClick={() => { setMenu(null); forgetCloudConsent(); }}>{t('forgetCloud')}</MenuItem>}
          <MenuItem onClick={() => { setMenu(null); forgetAll(); }}>{t('clear')}</MenuItem>
        </Menu>
      </Stack>

      <Box ref={list} data-testid="assistant-messages" sx={{ flex: 1, overflowY: 'auto', px: 2, py: 1.5, display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        {!history.messages.length && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{t('welcome')}</Typography>
        )}
        {history.messages.map(message => message.from === 'pending' ? (
          <Stack key={message.id} direction="row" alignItems="center" gap={0.75} data-testid="assistant-pending"
            sx={{ alignSelf: 'flex-start', px: 1.5, py: 1, borderRadius: 2, border: 1, borderColor: 'divider' }}>
            <CircularProgress size={14} />
            <Typography variant="body2" color="text.secondary">{t('answering')}</Typography>
          </Stack>
        ) : message.from === 'event' ? (
          <Stack key={message.id} direction="row" alignItems="center" gap={0.75} data-testid="assistant-event"
            sx={{ alignSelf: 'center', maxWidth: '95%', px: 1.25, py: 0.5, borderRadius: 4, border: 1, borderColor: 'divider' }}>
            <AutoAwesome sx={{ fontSize: 14 }} color={message.ok ? 'secondary' : 'error'} />
            <Typography variant="caption" color="text.secondary">{message.text}</Typography>
          </Stack>
        ) : message.from === 'ai' ? (
          <Stack key={message.id} gap={0.5} sx={{ alignSelf: 'flex-start', maxWidth: '90%' }} data-testid="assistant-ai">
            <Stack direction="row" alignItems="center" gap={0.5}>
              <AutoAwesome sx={{ fontSize: 14 }} color="secondary" />
              <Typography variant="caption" color="secondary.main" fontWeight={600}>{t('aiReplied', { provider: message.provider })}</Typography>
            </Stack>
            <Box data-testid="assistant-ai-reply" sx={{ px: 1.5, py: 1, borderRadius: 2, borderTopLeftRadius: 4, border: 1,
              borderColor: message.failed ? 'error.main' : 'secondary.main', bgcolor: theme.palette.mode === 'dark' ? 'rgba(206,147,216,0.08)' : 'rgba(156,39,176,0.06)' }}>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{message.text}</Typography>
            </Box>
            {message.actions.map((action, index) => (
              <Stack key={index} direction="row" alignItems="center" gap={0.5} data-testid="assistant-ai-action">
                {action.status === 'sent' ? <CheckCircleOutline color="success" sx={{ fontSize: 16 }} />
                  : action.status === 'waiting' ? <HourglassEmpty color="warning" sx={{ fontSize: 16 }} /> : <ErrorOutline color="error" sx={{ fontSize: 16 }} />}
                {action.controller && action.device_id ? (
                  <Link component="button" variant="caption" onClick={() => goTo(action.controller!, action.device_id!)}
                    aria-label={t('openDevice', { name: action.name })}>{action.name}</Link>
                ) : <Typography variant="caption">{action.name}</Typography>}
                <Typography variant="caption" color="text.secondary">· {t(`status_${action.status}`)}</Typography>
                {action.simulated && <Chip size="small" variant="outlined" color="info" label={t('simulated')} data-testid="assistant-ai-simulated"
                  sx={{ height: 18, fontSize: 11 }} />}
              </Stack>
            ))}
          </Stack>
        ) : message.from === 'me' ? (
          <Stack key={message.id} alignItems="flex-end" gap={0.25} sx={{ alignSelf: 'flex-end', maxWidth: '85%',
            '&:hover .assistant-forget, &:focus-within .assistant-forget': { opacity: 1 } }}>
            <Stack direction="row" alignItems="center" gap={0.5}>
              <Tooltip title={t('forgetOne')}>
                <IconButton size="small" className="assistant-forget" aria-label={t('forgetOne')} data-testid="assistant-forget"
                  onClick={() => forgetOne(message)} sx={{ opacity: { xs: 0.6, sm: 0 }, transition: 'opacity .15s' }}>
                  <DeleteOutline sx={{ fontSize: 16 }} />
                </IconButton>
              </Tooltip>
              <Box data-testid="assistant-mine" sx={{ px: 1.5, py: 1, borderRadius: 2, borderBottomRightRadius: 4,
                bgcolor: 'primary.main', color: 'primary.contrastText' }}>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{message.text}</Typography>
              </Box>
            </Stack>
            {message.spoken && (
              <Stack direction="row" alignItems="center" gap={0.25} data-testid="assistant-spoken">
                <MicNone sx={{ fontSize: 13 }} color="action" />
                <Typography variant="caption" color="text.secondary">
                  {t(message.spoken.satellite ? 'spokenSatellite' : message.spoken.where === 'central' ? 'spokenCentral' : message.spoken.where === 'local' ? 'spokenLocal' : 'spokenCloud', {
                    time: new Intl.DateTimeFormat(language === 'hu' ? 'hu-HU' : 'en-GB', { timeStyle: 'short' }).format(new Date(message.spoken.at)), name: message.spoken.satellite ?? '' })}
                </Typography>
              </Stack>
            )}
          </Stack>
        ) : (
          <Stack key={message.id} gap={0.75} sx={{ alignSelf: 'flex-start', maxWidth: '90%' }}>
            {message.local && <Typography variant="caption" color="text.secondary" data-testid="assistant-local">{t('localReplied')}</Typography>}
            <Box data-testid="assistant-reply" sx={{ px: 1.5, py: 1, borderRadius: 2, borderBottomLeftRadius: 4, bgcolor: 'action.hover' }}>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{message.text}</Typography>
            </Box>
            {message.answer?.results.map((result, index) => (
              <Stack key={index} direction="row" alignItems="center" gap={0.5} data-testid="assistant-result">
                {result.ok ? <CheckCircleOutline color="success" sx={{ fontSize: 16 }} /> : <ErrorOutline color="error" sx={{ fontSize: 16 }} />}
                {result.controller && result.device_id ? (
                  <Link component="button" variant="caption" onClick={() => goTo(result.controller!, result.device_id!)}
                    aria-label={t('openDevice', { name: result.name })}>
                    {result.ok ? result.name : t('failed', { name: result.name })}
                  </Link>
                ) : <Typography variant="caption">{result.ok ? result.name : t('failed', { name: result.name })}</Typography>}
              </Stack>
            ))}
            {message.answer?.links.map(link => (
              <Button key={`${link.controller}/${link.device_id}`} size="small" variant="text" startIcon={<OpenInNew fontSize="small" />}
                sx={{ alignSelf: 'flex-start' }} data-testid="assistant-link" onClick={() => goTo(link.controller, link.device_id)}>
                {t('openDevice', { name: link.label })}
              </Button>
            ))}
            {!!message.answer?.choices.length && (
              <Stack direction="row" flexWrap="wrap" gap={0.75}>
                {message.answer.choices.map(choice => (
                  <Button key={choice.id} size="small" variant="outlined" data-testid="assistant-choice"
                    disabled={busy || message !== last} onClick={() => choose(choice)} sx={{ textTransform: 'none' }}>
                    {choice.label}
                  </Button>
                ))}
              </Stack>
            )}
          </Stack>
        ))}
        {busy && <CircularProgress size={18} sx={{ alignSelf: 'flex-start', ml: 1 }} />}
      </Box>

      {!!shown.length && (
        <Box sx={{ px: 1, pt: 1, borderTop: 1, borderColor: 'divider' }} data-testid="assistant-suggestions">
          <Typography variant="caption" color="text.secondary" sx={{ px: 1 }}>{t('suggestions')}</Typography>
          {shown.map(sentence => (
            <Box key={sentence} component="button" type="button" onClick={() => say(sentence)} data-testid="assistant-suggestion" sx={{
              display: 'block', width: '100%', textAlign: 'left', border: 0, bgcolor: 'transparent', color: 'text.primary',
              font: 'inherit', fontSize: 14, px: 1, py: 0.6, borderRadius: 1, cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
              {sentence}
            </Box>
          ))}
        </Box>
      )}
      {(interim || uncertain || voiceError) && (
        <Box sx={{ px: 2, pt: 1 }} data-testid="assistant-voice-note">
          {interim && <Typography variant="body2" color="text.secondary" fontStyle="italic">{t('listeningNow')} {interim}</Typography>}
          {uncertain && (
            <Stack gap={0.5}>
              <Typography variant="caption" color="warning.main">{t('uncertain')}</Typography>
              {!!uncertain.alternatives.length && (
                <Stack direction="row" gap={0.5} flexWrap="wrap">
                  {uncertain.alternatives.map(item => <Chip key={item} size="small" variant="outlined" label={item} onClick={() => setText(item)} />)}
                </Stack>
              )}
            </Stack>
          )}
          {voiceError && <Typography variant="caption" color="error.main">{voiceError}</Typography>}
        </Box>
      )}
      {/* Starters only for an empty chat, and not when the user's AI answers (it needs no example sentences). */}
      {!text && !history.messages.length && aiMode === 'off' && (
        <Stack direction="row" gap={0.75} sx={{ px: 2, pt: 1, overflowX: 'auto' }} data-testid="assistant-starters">
          {quick.map(item => <Chip key={item} size="small" label={item} variant="outlined" onClick={() => say(item)} disabled={busy} />)}
        </Stack>
      )}
      <Stack component="form" direction="row" alignItems="center" gap={1} sx={{ m: 1.5, px: 1.5, py: 0.5, borderRadius: 6, bgcolor: 'action.hover' }}
        onSubmit={event => { event.preventDefault(); say(text); }}>
        <InputBase inputRef={input} value={text} onChange={event => setText(event.target.value.slice(0, 300))} placeholder={t('placeholder')}
          inputProps={{ 'aria-label': t('placeholder'), 'data-testid': 'assistant-input', maxLength: 300 }}
          sx={{ flex: 1, fontSize: 15, ...(uncertain ? { textDecoration: 'underline dotted', textDecorationColor: theme.palette.warning.main } : {}) }} />
        <MicButton language={language} disabled={busy} onInterim={setInterim} onSpeech={heard} onError={setVoiceError} />
        {api.getAiChat && (
          <Tooltip title={t('aiMenu')}>
            <Button size="small" variant={aiMode !== 'off' ? 'contained' : 'outlined'} color="secondary" data-testid="assistant-ai-button"
              aria-label={t('aiMenu')} startIcon={<AutoAwesome sx={{ fontSize: 16 }} />}
              onClick={event => (chat?.configured ? setAiMenu(event.currentTarget) : setSetup(true))}
              sx={{ minWidth: 0, px: 1, py: 0.25, borderRadius: 4, fontSize: 12 }}>{t('ai')}</Button>
          </Tooltip>
        )}
        <Menu anchorEl={aiMenu} open={!!aiMenu} onClose={() => setAiMenu(null)}>
          {([['off', t('aiOff')], ['fallback', t('aiFallback')], ['all', t('aiAll')]] as const).map(([value, label]) => (
            <MenuItem key={value} selected={chat?.mode === value} onClick={() => {
              setAiMenu(null);
              void api.setAiChatMode?.(value).then(setChat, () => undefined);
            }}>
              <ListItemIcon>{chat?.mode === value ? <Check fontSize="small" /> : null}</ListItemIcon>{label}
            </MenuItem>
          ))}
          <Divider />
          <MenuItem onClick={() => { setAiMenu(null); setSetup(true); }}>{t('aiSetup')}</MenuItem>
          <Typography variant="caption" color="text.secondary" component="div" sx={{ px: 2, py: 0.75, maxWidth: 280 }}>{t('aiOutgoing')}</Typography>
        </Menu>
        <IconButton type="submit" size="small" color="primary" aria-label={t('send')} disabled={busy || !text.trim()} data-testid="assistant-send">
          <Send fontSize="small" />
        </IconButton>
      </Stack>
      {picking && <VoicePicker voices={readOut.voices} voice={readOut.voice} onClose={() => setPicking(false)}
        onChoose={name => { readOut.save({ on: readOut.on, voice: name }); void speak(t('readOut'), readOut.lang, name); }} />}
      {setup && <AiChatSetup api={api} onClose={() => setSetup(false)} onSaved={saved => { setChat(saved); setSetup(false); }} />}
    </Paper>
  );
}
