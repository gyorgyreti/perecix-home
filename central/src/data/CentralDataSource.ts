import { ApiError as RefusedRequest, type AccessLevel, type AccountHint, type AccountPreferences, type AccountSummary, type AnalyticsData, type AnalyticsRange, type CameraLayout, type ControllerRun, type DashboardState, type DeviceCommand, type DeviceSettingsData, type LiveValue, type NightDimming, type Screen, type ScreenTile, type SettingValue, type WidgetSize } from '@george-home/shared-ui';
import type { AiActivityEvent, AiApproval, AiChatAnswer, AiChatInput, AiChatMode, AiChatSettings, AiRemote, AiSignInRequest, AiTokenExtra, AiPolicyInput, AiPolicyOverview, AiOptions, AiStopped, AssistAnswer, AssistRequest, AssistSuggestions, ScreenInput, ApiToken, AccessItem, CameraMirrorInfo, CameraRecordingEntry, AccessRequest, AddDeviceInput, DeviceLabels, SimulateDeviceInput, PlaceSimulatedInput, PairingOffer, Discovery, HandoverPreview, AccountDetails, AdminUser, AutomationInput, AutomationsData, CatalogController, CentralApi, ConnectionStatus, Grant, RemoteAccess, RemoteUsage, EventFilter, EventPage, HomeUpdateAction, HomeUpdateState, MailMessage, MailSettingsData, MailSettingsInput, RegistrationData, SetupState, BroughtRules, ImportedHome, SceneInput, SceneRunResult, PluginInfo, PluginSettingValue, SatelliteInput, VoiceTurn } from './api';
import { errorText } from './errorTexts';

/** A refusal with its reason in the UI's language (the central's own is in English). */
class ApiError extends RefusedRequest {
  constructor(message: string, ...rest: [status: number, code?: string, fieldErrors?: Record<string, string>, hint?: AccountHint]) {
    super(errorText(message), ...rest);
  }
}

/** A change of the live state: replaced top-level parts, replaced controllers (by id), removed parts. */
interface StatePatch {
  $patch: Partial<DashboardState>;
  $edges?: DashboardState['edges'];
  $removed?: string[];
}

/** How long a tab may stay in the background before its live connection is stopped. */
const HIDDEN_PAUSE_MS = 30000;

interface ApiResponse {
  response: Response;
  body: { error?: string; code?: string; id?: string; command_id?: string };
}

async function post(path: string, body: unknown): Promise<ApiResponse> {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return { response, body: await response.json() as ApiResponse['body'] };
}

type SettingsResponse = DeviceSettingsData & { error?: string; code?: string; errors?: Record<string, string>; hint?: AccountHint };

type Failure = { error?: string; code?: string; errors?: Record<string, string>; hint?: AccountHint };

/** GET or POST to the central; a refusal becomes an ApiError with its code and field errors. */
/** A picture (a camera's), or an ApiError with the central's reason. */
async function picture(path: string): Promise<Blob> {
  const response = await fetch(path, { cache: 'no-store' });
  if (!response.ok) {
    let failure: Failure = {};
    try { failure = await response.json() as Failure; } catch { /* not JSON */ }
    throw new ApiError(failure.error ?? 'The picture is not available.', response.status, failure.code);
  }
  return response.blob();
}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(path, body === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  let data: T & Failure;
  try {
    data = await response.json() as T & Failure;
  } catch {
    throw new ApiError('The central cannot be reached.', response.status);
  }
  if (!response.ok) throw new ApiError(data.error ?? 'The action failed.', response.status, data.code, data.errors, data.hint);
  return data;
}

function settingsResult(response: Response, body: SettingsResponse): DeviceSettingsData {
  if (!response.ok) throw new ApiError(body.error ?? 'Device settings failed.', response.status, body.code, body.errors, body.hint);
  return body;
}

type PingAnswer = { role: string; epoch: number; port: number };

/** Asks one port of this host whether the central runs there (any node may hold the role). */
async function ping(port: number): Promise<PingAnswer | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1500);
  try {
    const response = await fetch(`${location.protocol}//${location.hostname}:${port}/api/ping`, { cache: 'no-store', signal: controller.signal });
    const body = await response.json() as PingAnswer;
    return body.role === 'central' ? body : null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export class CentralDataSource implements CentralApi {
  private latest?: DashboardState;
  private connection: ConnectionStatus = 'live';
  /** Set while logging out: the central then closes the live connection, which is not a lost central. */
  private endingSession = false;
  private readonly connectionWatchers = new Set<(status: ConnectionStatus) => void>();
  private readonly subscribers = new Set<(state: DashboardState) => void>();
  private readonly commandWaiters = new Map<string, {
    resolve: (state: DashboardState) => void;
    reject: (error: Error) => void;
  }>();
  private readonly unacknowledgedCommands = new Set<{
    target: string;
    deviceId: string;
    command: DeviceCommand;
    startedAt: number;
    resolve: (state: DashboardState) => void;
    reject: (error: Error) => void;
  }>();

  async login(email: string, password: string, code?: string) {
    await call('/api/login', code ? { email, password, code } : { email, password });
  }

  setupTwoFactor(currentPassword: string) {
    return call<{ secret: string; uri: string }>('/api/account/2fa/setup', { current_password: currentPassword });
  }

  enableTwoFactor(code: string) {
    return call<{ backup_codes: string[] }>('/api/account/2fa/enable', { code });
  }

  async disableTwoFactor(currentPassword: string) {
    await call('/api/account/2fa/disable', { current_password: currentPassword });
  }

  async resetTwoFactor(userId: string) {
    await call('/api/admin/users/2fa-reset', { user_id: userId });
  }

  async register(data: RegistrationData) {
    await call('/api/register', data);
  }

  getSetup() {
    return call<SetupState>('/api/setup');
  }

  async setUp(data: RegistrationData & { timezone?: string; now?: number }) {
    await call('/api/setup', data);
  }

  async tellTime(now: number) {
    await call('/api/clock', { now });
  }

  async setCameraLayout(target: string, deviceId: string, layout: CameraLayout | null, scope: 'mine' | 'home') {
    await call('/api/devices/camera-layout', { target, device_id: deviceId, layout, scope });
  }

  async setDeviceApps(target: string, deviceId: string, apps: { app: string; name: string; icon?: string }[]) {
    await call('/api/devices/apps', { target, device_id: deviceId, apps });
  }

  async forgotPassword(email: string, language?: string) {
    await call('/api/password/forgot', { email, language });
  }

  async resetPassword(token: string, password: string) {
    await call('/api/password/reset', { token, password });
  }

  getAccount() {
    return call<AccountDetails>('/api/account');
  }

  async updateProfile(data: { name?: string; email?: string; current_password?: string }) {
    return call<AccountSummary>('/api/account/profile', data);
  }

  async changePassword(currentPassword: string, newPassword: string) {
    await call('/api/account/password', { current_password: currentPassword, new_password: newPassword });
  }

  getDeviceDiagnostics(target: string, deviceId: string) {
    return call<unknown>(`/api/devices/diagnostics?${new URLSearchParams({ target, device_id: deviceId })}`);
  }

  async listApiTokens() {
    return (await call<{ tokens: ApiToken[] }>('/api/account/tokens')).tokens;
  }

  createApiToken(name: string, scope: ApiToken['scope'], extra?: AiTokenExtra) {
    return call<{ token: string; record: ApiToken }>('/api/account/tokens/create', { name, scope, ...(extra ?? {}) });
  }

  async renewApiToken(id: string, days?: number) {
    await call('/api/account/tokens/renew', { id, ...(days ? { days } : {}) });
  }

  async tryVoice(values: { voice: string; speed: string }) {
    await call('/api/voice/try', values);
  }

  async setVoiceMuted(muted: boolean) {
    await call('/api/voice/mute', { muted });
  }

  async setSatelliteMuted(muted: boolean, id?: string) {
    await call('/api/satellites/mute', { muted, ...(id ? { id } : {}) });
  }

  async addSatellite(input: SatelliteInput) {
    await call('/api/satellites/add', input);
  }

  async updateSatellite(id: string, changes: Partial<Pick<SatelliteInput, 'name' | 'room' | 'user_id'>>) {
    await call('/api/satellites/update', { id, ...changes });
  }

  async removeSatellite(id: string) {
    await call('/api/satellites/remove', { id });
  }

  async sayToSatellite(id: string, text: string, others: boolean) {
    await call('/api/satellites/say', { id, text, others });
  }

  async dropSatellite(id: string) {
    await call('/api/satellites/drop', { id });
  }

  getHomeUpdate() {
    return call<HomeUpdateState>('/api/admin/update');
  }

  homeUpdate(action: HomeUpdateAction, on?: boolean) {
    return call<HomeUpdateState>(`/api/admin/update/${action}`, action === 'daily' ? { on: !!on } : {});
  }

  async getPlugins() {
    return (await call<{ plugins: PluginInfo[] }>('/api/admin/plugins')).plugins;
  }

  async getPluginLicence(id: string) {
    return (await call<{ text: string }>(`/api/admin/plugins/licence?id=${encodeURIComponent(id)}`)).text;
  }

  async enablePlugin(id: string, accept: boolean, withRequirements: boolean) {
    return (await call<{ plugins: PluginInfo[] }>('/api/admin/plugins/enable', { id, accept, with_requirements: withRequirements })).plugins;
  }

  async disablePlugin(id: string) {
    return (await call<{ plugins: PluginInfo[] }>('/api/admin/plugins/disable', { id })).plugins;
  }

  async setPluginSettings(id: string, values: Record<string, PluginSettingValue>) {
    return (await call<{ plugins: PluginInfo[] }>('/api/admin/plugins/settings', { id, values })).plugins;
  }

  getAiPolicy() {
    return call<AiPolicyOverview>('/api/ai/policy');
  }

  async setAiPolicy(input: AiPolicyInput) {
    await call('/api/ai/policy', input);
  }

  async decideAiApproval(id: string, approve: boolean, data?: unknown) {
    return (await call<{ approval: AiApproval }>('/api/ai/approvals/decide', { id, approve, ...(data ? { data } : {}) })).approval;
  }

  setAiOptions(options: Partial<AiOptions>) {
    return call<{ options: AiOptions }>('/api/ai/options', options);
  }

  setAiStop(on: boolean, everyone?: boolean) {
    return call<{ stopped: AiStopped }>('/api/ai/stop', { on, ...(everyone ? { everyone } : {}) });
  }

  async revokeApiToken(id: string) {
    await call('/api/account/tokens/revoke', { id });
  }

  getAiChat() {
    return call<AiChatSettings>('/api/ai/chat');
  }

  saveAiChat(input: AiChatInput) {
    return call<AiChatSettings>('/api/ai/chat/settings', input);
  }

  checkAiChat(input: AiChatInput) {
    return call<{ models: string[] }>('/api/ai/chat/check', input);
  }

  setAiChatMode(mode: AiChatMode) {
    return call<AiChatSettings>('/api/ai/chat/mode', { mode });
  }

  async prepareCopilot() {
    await call('/api/ai/chat/copilot/prepare', {});
  }

  async removeAiChat() {
    await call('/api/ai/chat/remove', {});
  }

  askAiChat(text: string, language: 'hu' | 'en', conversationId?: string) {
    return call<AiChatAnswer>('/api/ai/chat/ask', { text, language, ...(conversationId ? { conversation_id: conversationId } : {}) });
  }

  getVoiceTurns(since: number) {
    return call<{ turns: VoiceTurn[]; cleared_at: number | null }>(`/api/voice/turns?since=${since}`);
  }

  async forgetAssistant(options: { userId?: string; one?: boolean; turnId?: string }) {
    await call('/api/assistant/forget', { ...(options.userId ? { user_id: options.userId } : {}),
      ...(options.one ? { one: true } : {}), ...(options.turnId ? { turn_id: options.turnId } : {}) });
  }

  async getAiActivity(since: number) {
    return (await call<{ events: AiActivityEvent[] }>('/api/ai/activity?since=' + since)).events;
  }

  getAiRemote() {
    return call<AiRemote>('/api/ai/remote');
  }

  async prepareAiSignIn(choice: { read_only: boolean; camera: boolean; name: string }) {
    await call('/api/ai/oauth/prepare', choice);
  }

  getAiSignIn(id: string) {
    return call<AiSignInRequest>('/api/ai/oauth/request?id=' + encodeURIComponent(id));
  }

  decideAiSignIn(id: string, choice: { allow: boolean; read_only?: boolean; camera?: boolean; name?: string }) {
    return call<{ redirect: string }>('/api/ai/oauth/decide', { id, ...choice });
  }

  setNotificationChannels(channels: { email?: boolean; push?: boolean }) {
    return call<AccountDetails>('/api/account/notifications', channels);
  }

  subscribePush(subscription: PushSubscriptionJSON) {
    return call<AccountDetails>('/api/push/subscribe', subscription);
  }

  unsubscribePush(endpoint: string) {
    return call<AccountDetails>('/api/push/unsubscribe', { endpoint });
  }

  async sendTestNotification() {
    await call('/api/push/test', {});
  }

  async getMailbox() {
    return (await call<{ messages: MailMessage[] }>('/api/mailbox')).messages;
  }

  async markNotificationsRead(ids: string[] | 'all') {
    await call('/api/notifications/read', ids === 'all' ? { all: true } : { ids });
  }

  async getCatalog() {
    return (await call<{ controllers: CatalogController[] }>('/api/catalog')).controllers;
  }

  async getOwnRequests() {
    return (await call<{ requests: AccessRequest[] }>('/api/access-requests')).requests;
  }

  async requestAccess(items: AccessItem[], level: AccessLevel, message: string) {
    return (await call<{ requests: AccessRequest[] }>('/api/access-requests', { items, level, message })).requests;
  }

  async cancelRequest(id: string) {
    await call('/api/access-requests/cancel', { id });
  }

  async getUsers() {
    return (await call<{ users: AdminUser[] }>('/api/admin/users')).users;
  }

  async getAllRequests() {
    return (await call<{ requests: AccessRequest[] }>('/api/admin/requests')).requests;
  }

  async decideRequest(id: string, approve: boolean, level?: AccessLevel) {
    await call('/api/admin/requests/decide', { id, approve, ...(level ? { level } : {}) });
  }

  async setUserAccess(userId: string, grants: Grant[]) {
    return (await call<{ user: AdminUser }>('/api/admin/users/access', { user_id: userId, grants })).user;
  }

  async setUserRole(userId: string, role: 'admin' | 'user') {
    return (await call<{ user: AdminUser }>('/api/admin/users/role', { user_id: userId, role })).user;
  }

  async deleteUser(userId: string) {
    await call('/api/admin/users/delete', { user_id: userId });
  }

  getMailSettings() {
    return call<MailSettingsData>('/api/admin/mail');
  }

  saveMailSettings(settings: MailSettingsInput) {
    return call<MailSettingsData>('/api/admin/mail', settings);
  }

  sendTestMail(to: string) {
    return call<MailSettingsData>('/api/admin/mail/test', { to });
  }

  holdMail(minutes: number) {
    return call<MailSettingsData>('/api/admin/mail/hold', { minutes });
  }

  runScene(id: string) {
    return call<SceneRunResult>('/api/scenes/run', { id });
  }

  getAutomations() {
    return call<AutomationsData>('/api/automations');
  }

  async saveScene(scene: SceneInput) {
    return (await call<{ data: AutomationsData }>('/api/scenes', scene)).data;
  }

  async deleteScene(id: string) {
    return (await call<{ data: AutomationsData }>('/api/scenes/delete', { id })).data;
  }

  async saveAutomation(automation: AutomationInput) {
    return (await call<{ data: AutomationsData }>('/api/automations', automation)).data;
  }

  async deleteAutomation(id: string) {
    return (await call<{ data: AutomationsData }>('/api/automations/delete', { id })).data;
  }

  async runAutomation(id: string) {
    return (await call<{ data: AutomationsData }>('/api/automations/run', { id })).data;
  }

  async setAutomationLocation(latitude: number, longitude: number) {
    return (await call<{ data: AutomationsData }>('/api/automations/location', { latitude, longitude })).data;
  }

  async setStandby(id: string, standby: boolean) {
    await call('/api/admin/cluster/standby', { id, standby });
  }

  handover(id: string) {
    return call<{ central: string; central_port: number }>('/api/admin/cluster/handover', { id });
  }

  getRemoteAccess() {
    return call<RemoteAccess>('/api/admin/remote');
  }

  setRemoteAccess(settings: { enabled: boolean }) {
    return call<RemoteAccess>('/api/admin/remote', settings);
  }

  rotateRemoteAccess() {
    return call<RemoteAccess>('/api/admin/remote/rotate', {});
  }

  getRemoteUsage() {
    return call<RemoteUsage>('/api/admin/remote/usage');
  }

  getEvents(filter: EventFilter) {
    const query = new URLSearchParams();
    if (filter.kind) query.set('kind', filter.kind);
    if (filter.actor) query.set('actor', filter.actor);
    if (filter.device) query.set('device', filter.device);
    if (filter.since !== undefined) query.set('since', String(filter.since));
    if (filter.failed) query.set('failed', '1');
    if (filter.before !== undefined) query.set('before', String(filter.before));
    const text = query.toString();
    return call<EventPage>(`/api/admin/events${text ? `?${text}` : ''}`);
  }

  watchConnection(onChange: (status: ConnectionStatus) => void) {
    this.connectionWatchers.add(onChange);
    onChange(this.connection);
    return () => { this.connectionWatchers.delete(onChange); };
  }

  private setConnection(status: ConnectionStatus) {
    if (status === this.connection) return;
    this.connection = status;
    for (const watcher of this.connectionWatchers) watcher(status);
  }

  /** The central with the highest epoch among every controller that can hold the role, or null. */
  private async findCentral(): Promise<PingAnswer | null> {
    const ownPort = Number(location.port || (location.protocol === 'https:' ? 443 : 80));
    const ports = [...new Set([ownPort, ...(this.latest?.cluster?.nodes ?? []).map(node => node.central_port)])];
    const answers = (await Promise.all(ports.map(ping))).filter((answer): answer is PingAnswer => answer !== null);
    return answers.sort((a, b) => b.epoch - a.epoch)[0] ?? null;
  }

  async logout() {
    this.endingSession = true;
    try {
      const { response, body } = await post('/api/logout', {});
      if (!response.ok) throw new ApiError(body.error ?? 'Signing out failed.', response.status, body.code);
    } catch (error) {
      this.endingSession = false;
      throw error;
    }
    // A next login starts without an old "searching" banner.
    this.setConnection('live');
  }

  async load(): Promise<DashboardState> {
    const response = await fetch('/api/state');
    if (!response.ok) {
      if (response.status === 401) throw new ApiError("Sign in to the central's web interface.", 401, 'logged_out');
      throw new Error(errorText('The central cannot be reached.'));
    }
    const state = await response.json() as DashboardState;
    this.receiveState(state);
    return state;
  }

  subscribe(onState: (state: DashboardState) => void, onError: (error: Error) => void) {
    let active = true;
    let socket: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let paused = false;
    let hiddenTimer: ReturnType<typeof setTimeout> | undefined;
    this.endingSession = false;
    this.subscribers.add(onState);
    if (this.latest) onState(this.latest);
    // The session ended elsewhere (logout in another tab, expiry): back to the login page, no more searching.
    const ended = (error: unknown) => {
      if (!(error instanceof ApiError && error.status === 401)) return false;
      this.setConnection('live');
      onError(error);
      return true;
    };
    const connect = () => {
      if (!active || paused) return;
      const port = this.latest?.websocket_port;
      if (!port) {
        retry = setTimeout(connect, 1000);
        return;
      }
      const devProxy = location.port === '5173';
      // Over the internet (remote access, HTTPS) the live state comes on the page's own address.
      const remote = location.protocol === 'https:';
      const current = new WebSocket(remote ? `wss://${location.host}/browser`
        : devProxy ? `ws://${location.host}/browser` : `ws://${location.hostname}:${port}/browser`);
      socket = current;
      current.onmessage = event => {
        try {
          // The first message is the whole state, the later ones only what changed.
          const message = JSON.parse(event.data) as DashboardState | StatePatch;
          this.receiveState('$patch' in message ? this.applyPatch(message) : message);
        } catch {
          onError(new Error(errorText('The central sent a faulty state.')));
        }
      };
      current.onopen = () => this.setConnection('live');
      current.onclose = () => {
        // A socket closed on purpose (the tab went to the background) or already replaced: nothing to do.
        // Logging out: the central closes the connection of the ended session.
        if (!active || socket !== current || this.endingSession) return;
        this.setConnection('searching');
        if (devProxy) {
          retry = setTimeout(connect, 2000);
          return;
        }
        if (remote) {
          // The public address follows the central role by itself: just come back to it.
          const again = () => {
            if (!active) return;
            void this.load().then(connect, error => { if (!ended(error)) retry = setTimeout(again, 1500); });
          };
          retry = setTimeout(again, 1500);
          return;
        }
        // The central may have moved to another controller (failover or handover): look for it on every
        // controller that can hold the role, and move this page there; same port means it came back.
        const search = async () => {
          if (!active) return;
          const found = await this.findCentral();
          if (!active) return;
          const ownPort = location.port || (location.protocol === 'https:' ? '443' : '80');
          if (found && String(found.port) !== ownPort) {
            location.replace(`${location.protocol}//${location.hostname}:${found.port}${location.pathname}${location.search}${location.hash}`);
          } else if (found) {
            void this.load().then(connect, error => { if (!ended(error)) retry = setTimeout(search, 1500); });
          } else {
            retry = setTimeout(search, 1500);
          }
        };
        retry = setTimeout(() => void search(), 500);
      };
    };
    // A tab in the background for a while stops its live connection (no data used for a page nobody looks
    // at); back in front it reconnects and gets the whole state again at once.
    const onVisibility = () => {
      if (document.hidden) {
        clearTimeout(hiddenTimer);
        hiddenTimer = setTimeout(() => {
          if (!socket || socket.readyState !== WebSocket.OPEN) return;
          paused = true;
          const closing = socket;
          socket = undefined;
          closing.close();
        }, HIDDEN_PAUSE_MS);
      } else {
        clearTimeout(hiddenTimer);
        if (paused) {
          paused = false;
          connect();
        }
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    void this.load().then(() => connect()).catch(error => onError(error as Error));
    return () => {
      active = false;
      if (retry) clearTimeout(retry);
      clearTimeout(hiddenTimer);
      document.removeEventListener('visibilitychange', onVisibility);
      const closing = socket;
      socket = undefined;
      closing?.close();
      this.subscribers.delete(onState);
    };
  }

  /** The state with a change from the central applied (top-level parts replaced, controllers by id). */
  private applyPatch(message: StatePatch): DashboardState {
    if (!this.latest) throw new Error('A change arrived before the state');
    const next = { ...this.latest, ...message.$patch } as DashboardState;
    if (message.$edges) {
      const changed = new Map(message.$edges.map(edge => [edge.id, edge]));
      next.edges = next.edges.map(edge => changed.get(edge.id) ?? edge);
    }
    for (const key of message.$removed ?? []) delete (next as unknown as Record<string, unknown>)[key];
    return next;
  }

  private receiveState(state: DashboardState) {
    this.latest = state;
    for (const subscriber of this.subscribers) subscriber(state);
    for (const command of state.commands) {
      const waiter = this.commandWaiters.get(command.id);
      if (!waiter) continue;
      if (command.status === 'completed') {
        this.commandWaiters.delete(command.id);
        waiter.resolve(state);
      } else if (command.status === 'failed' || command.status === 'expired') {
        this.commandWaiters.delete(command.id);
        waiter.reject(new ApiError(command.status === 'expired' ? 'The command expired.' : 'The command failed.', 409, command.error));
      }
    }
    this.correlateUnacknowledgedCommands(state);
  }

  private correlateUnacknowledgedCommands(state: DashboardState) {
    for (const unknown of this.unacknowledgedCommands) {
      const command = state.commands.find(candidate =>
        candidate.edge_id === unknown.target && candidate.device_id === unknown.deviceId &&
        (unknown.command.action !== undefined
          ? candidate.action === unknown.command.action && JSON.stringify(candidate.params) === JSON.stringify(unknown.command.params)
          : 'brightness' in unknown.command
            ? candidate.brightness === unknown.command.brightness
            : candidate.on === unknown.command.on) && candidate.created_at !== undefined &&
        candidate.created_at >= unknown.startedAt - 1);
      if (!command) continue;
      this.unacknowledgedCommands.delete(unknown);
      void this.waitForCommand(command.id).then(unknown.resolve, unknown.reject);
    }
  }

  private async waitForCommand(commandId: string): Promise<DashboardState> {
    const state = this.latest;
    const known = state?.commands.find(command => command.id === commandId);
    if (known?.status === 'completed' && state) return state;
    if (known?.status === 'failed' || known?.status === 'expired') {
      throw new ApiError(known.status === 'expired' ? 'The command expired.' : 'The command failed.', 409, known.error);
    }

    return new Promise<DashboardState>((resolve, reject) => {
      this.commandWaiters.set(commandId, { resolve, reject });
    });
  }

  private waitForUnacknowledged(target: string, deviceId: string, command: DeviceCommand,
    startedAt: number): Promise<DashboardState> {
    return new Promise<DashboardState>((resolve, reject) => {
      const waiter = { target, deviceId, command, startedAt, resolve, reject };
      this.unacknowledgedCommands.add(waiter);
      if (this.latest) this.correlateUnacknowledgedCommands(this.latest);
    });
  }

  async command(target: string, deviceId: string, command: DeviceCommand): Promise<DashboardState> {
    const startedAt = Date.now() / 1000;
    let result: ApiResponse;
    try {
      result = await post('/api/command', { target, device_id: deviceId, ...command });
    } catch {
      return this.waitForUnacknowledged(target, deviceId, command, startedAt);
    }
    if (!result.response.ok) {
      const failure = result.body as { error?: string; code?: string };
      throw new ApiError(failure.error ?? 'The command failed.', result.response.status, failure.code);
    }

    const commandId = result.body.id ?? result.body.command_id;
    if (!commandId && (result.response.status === 202)) {
      return this.waitForUnacknowledged(target, deviceId, command, startedAt);
    }
    if (!commandId) throw new Error(errorText('The central gave no command id; the result cannot be confirmed.'));
    return this.waitForCommand(commandId);
  }

  async renameController(id: string, name: string) {
    const { response, body } = await post('/api/controllers/rename', { id, name });
    if (!response.ok) throw new ApiError(body.error ?? 'Renaming failed.', response.status, body.code);
  }

  async renameDevice(target: string, deviceId: string, name: string) {
    const { response, body } = await post('/api/devices/settings', { target, device_id: deviceId, name });
    if (!response.ok) throw new ApiError(body.error ?? 'Renaming the device failed.', response.status, body.code);
  }

  async setWidgetSize(target: string, deviceId: string, size: WidgetSize | null) {
    const { response, body } = await post('/api/layout', { target, device_id: deviceId, size });
    if (!response.ok) throw new ApiError(body.error ?? "Saving the widget's size failed.", response.status, body.code);
  }

  async setPreferences(preferences: { [K in keyof AccountPreferences]?: AccountPreferences[K] | null }) {
    const { response, body } = await post('/api/preferences', preferences);
    if (!response.ok) throw new ApiError(body.error ?? 'Preferences could not be saved.', response.status, body.code);
  }

  async deleteController(id: string) {
    const { response, body } = await post('/api/controllers/delete', { id });
    if (!response.ok) throw new ApiError(body.error ?? 'Delete failed.', response.status, body.code);
  }

  async deleteDevice(target: string, deviceId: string) {
    const { response, body } = await post('/api/devices/delete', { target, device_id: deviceId });
    if (!response.ok) throw new ApiError(body.error ?? 'Delete failed.', response.status, body.code);
  }

  async listScreens() {
    return (await call<{ screens: Screen[] }>('/api/screens')).screens;
  }

  async createScreen(input: ScreenInput) {
    return (await call<{ id: string }>('/api/screens', input)).id;
  }

  async updateScreen(id: string, change: { name?: string; background?: string; tile_style?: 'frosted' | 'clear'; locked?: boolean; night?: NightDimming | null }) {
    await call('/api/screens/update', { id, ...change });
  }

  async deleteScreen(id: string) {
    await call('/api/screens/delete', { id });
  }

  async saveScreenTiles(id: string, tiles: ScreenTile[]) {
    await call('/api/screens/tiles', { id, tiles: tiles.map(({ target, device_id, col, row, size, live }) =>
      ({ target, device_id, col, row, size, live: live === true })) });
  }

  async getScreenSettings() {
    return call<{ live_limit: number }>('/api/admin/screens');
  }

  async setScreenSettings(settings: { live_limit: number }) {
    return call<{ live_limit: number }>('/api/admin/screens', settings);
  }

  async uploadScreenBackground(id: string, file: Blob) {
    // The picture goes as it is (the JSON requests are limited to 64 KB).
    const response = await fetch(`/api/screens/background?${new URLSearchParams({ id })}`, {
      method: 'POST', headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file,
    });
    let data: { background?: string; error?: string; code?: string } = {};
    try { data = await response.json() as typeof data; } catch { /* a refused upload may have no body */ }
    if (!response.ok || !data.background) {
      throw new ApiError(data.error ?? 'Uploading the picture failed.', response.status, data.code ?? (response.status === 413 ? 'image_too_large' : undefined));
    }
    return data.background;
  }

  readHomeBackup(file: Blob, onProgress?: (share: number) => void) {
    // XMLHttpRequest: a backup can be gigabytes, and fetch does not tell how much of it has been sent.
    return new Promise<ImportedHome>((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open('POST', '/api/home-import');
      request.setRequestHeader('Content-Type', 'application/x-tar');
      request.upload.onprogress = event => { if (event.lengthComputable) onProgress?.(event.loaded / event.total); };
      request.onerror = () => reject(new ApiError('The backup could not be sent.', 0, 'backup_not_sent'));
      request.onload = () => {
        let data: Partial<ImportedHome> & { error?: string; code?: string } = {};
        try { data = JSON.parse(request.responseText) as typeof data; } catch { /* no body */ }
        if (request.status === 200 && data.id) resolve(data as ImportedHome);
        else reject(new ApiError(data.error ?? 'The backup could not be read.', request.status, data.code ?? 'not_a_backup'));
      };
      request.send(file);
    });
  }

  async waitingHome() {
    return (await call<{ home: ImportedHome | null }>('/api/home-import/waiting', {})).home;
  }

  async importHomeDevice(id: string, index: number, target: string) {
    await call('/api/home-import/device', { id, index, target });
  }

  bringHomeRules(id: string) {
    return call<BroughtRules>('/api/home-import/rules', { id });
  }

  async endHomeImport(id: string) {
    await call('/api/home-import/end', { id });
  }

  screenImageUrl(imageId: string) {
    return `/api/screens/image/${encodeURIComponent(imageId)}`;
  }

  async getAnalytics(target: string, deviceId: string, range: AnalyticsRange): Promise<AnalyticsData> {
    const query = new URLSearchParams({ target, device_id: deviceId, range });
    const response = await fetch(`/api/analytics?${query}`);
    const body = await response.json() as AnalyticsData & { error?: string; code?: string };
    if (!response.ok) throw new ApiError(body.error ?? 'Analytics could not be loaded.', response.status, body.code);
    return body;
  }

  async getDeviceSettings(target: string, deviceId: string): Promise<DeviceSettingsData> {
    const query = new URLSearchParams({ target, device_id: deviceId });
    const response = await fetch(`/api/device-settings?${query}`);
    return settingsResult(response, await response.json() as SettingsResponse);
  }

  async saveDeviceSettings(target: string, deviceId: string, values: Record<string, SettingValue>): Promise<DeviceSettingsData> {
    const { response, body } = await post('/api/device-settings', { target, device_id: deviceId, values });
    return settingsResult(response, body as SettingsResponse);
  }

  async runDeviceAction(target: string, deviceId: string, action: string, params?: Record<string, unknown>): Promise<DeviceSettingsData> {
    const { response, body } = await post('/api/device-action', { target, device_id: deviceId, action, params: params ?? {} });
    return settingsResult(response, body as SettingsResponse);
  }

  async discoverDevices(target: string, listen = 0): Promise<Discovery> {
    const response = await fetch(`/api/devices/discover?${new URLSearchParams({ target, listen: String(listen) })}`);
    const body = await response.json() as Discovery & { error?: string; code?: string };
    if (!response.ok) throw new ApiError(body.error ?? 'The devices could not be listed.', response.status, body.code);
    return body;
  }

  async importDeviceKeys(target: string, entries: unknown[]) {
    const { response, body } = await post('/api/devices/keys', { target, entries });
    if (!response.ok) throw new ApiError(body.error ?? 'The keys could not be imported.', response.status, body.code);
    return body as unknown as { imported: number; skipped: number; adopted?: number };
  }

  async cloudDeviceKeys(target: string, credentials: { access_id: string; access_secret: string; region: string; keep?: boolean }) {
    const { response, body } = await post('/api/devices/cloud-keys', { target, ...credentials });
    if (!response.ok) throw new ApiError(body.error ?? 'The keys could not be fetched.', response.status, body.code);
    return body as unknown as { imported: number; skipped: number; adopted?: number; kept?: boolean };
  }

  async cloudForget(target: string) {
    const { response, body } = await post('/api/devices/cloud-forget', { target });
    if (!response.ok) throw new ApiError(body.error ?? 'The account could not be forgotten.', response.status, body.code);
  }

  async addDevice(target: string, input: AddDeviceInput) {
    const { response, body } = await post('/api/devices/add', { target, ...input });
    if (!response.ok) throw new ApiError(body.error ?? 'The device could not be added.', response.status, body.code);
  }

  async assist(request: AssistRequest) {
    return call<AssistAnswer>('/api/v1/assist', request);
  }

  async assistSuggestions(language: 'hu' | 'en') {
    return call<AssistSuggestions>(`/api/v1/assist/suggestions/${language}`);
  }

  async setDeviceLabels(target: string, deviceId: string, channels: DeviceLabels[], split?: boolean) {
    const { response, body } = await post('/api/devices/labels', { target, device_id: deviceId, channels,
      ...(split === undefined ? {} : { split }) });
    if (!response.ok) throw new ApiError(body.error ?? 'The tags could not be saved.', response.status, body.code);
  }

  async simulateDevice(target: string, input: SimulateDeviceInput) {
    const { response, body } = await post('/api/devices/simulate', { target, ...input });
    if (!response.ok) throw new ApiError(body.error ?? 'The simulated device could not be added.', response.status, body.code);
  }

  liveDevice(target: string, deviceId: string, value: LiveValue) {
    // Not awaited and not retried: the next value, or the final command, follows anyway.
    void post('/api/devices/live', { target, device_id: deviceId, ...value }).catch(() => undefined);
  }

  async startTvPairing(target: string, address: string) {
    const { response, body } = await post('/api/devices/pair-start', { target, address });
    if (!response.ok) throw new ApiError(body.error ?? 'Pairing could not be started.', response.status, body.code);
    const code = (body as { simulated_code?: unknown }).simulated_code;
    return { simulated_code: typeof code === 'string' ? code : undefined };
  }

  async placeSimulatedDevice(target: string, input: PlaceSimulatedInput) {
    const { response, body } = await post('/api/devices/simulate-place', { target, ...input });
    if (!response.ok) throw new ApiError(body.error ?? 'The simulated device could not be placed.', response.status, body.code);
  }

  async unplaceSimulatedDevice(target: string, address: string) {
    const { response, body } = await post('/api/devices/simulate-unplace', { target, address });
    if (!response.ok) throw new ApiError(body.error ?? 'The simulated device could not be removed.', response.status, body.code);
  }

  async cameraSnapshot(target: string, deviceId: string) {
    return picture(`/api/camera/snapshot?${new URLSearchParams({ target, device_id: deviceId })}`);
  }

  async cameraEvents(target: string, deviceId: string) {
    const body = await call<{ pictures: { id: string; at: number; event: string }[] }>(
      `/api/camera/events?${new URLSearchParams({ target, device_id: deviceId })}`);
    return body.pictures;
  }

  async cameraEventPicture(target: string, deviceId: string, id: string) {
    return picture(`/api/camera/event?${new URLSearchParams({ target, device_id: deviceId, id })}`);
  }

  async cameraSnapshotSized(target: string, deviceId: string, width?: number) {
    return picture(`/api/camera/snapshot?${new URLSearchParams({ target, device_id: deviceId, ...(width ? { width: String(width) } : {}) })}`);
  }

  async cameraLive(target: string, deviceId: string, signal: AbortSignal) {
    return fetch(`/api/camera/live?${new URLSearchParams({ target, device_id: deviceId })}`, { signal, cache: 'no-store' });
  }

  async cameraReplay(target: string, deviceId: string, start: number, signal: AbortSignal) {
    return fetch(`/api/camera/live?${new URLSearchParams({ target, device_id: deviceId, from: String(start) })}`, { signal, cache: 'no-store' });
  }

  async cameraStorage(target: string, deviceId: string) {
    const body = await call<{ storage: { from: number; until: number } | null }>(
      `/api/camera/storage?${new URLSearchParams({ target, device_id: deviceId })}`);
    return body.storage;
  }

  async cameraRecordings(target: string, deviceId: string) {
    const body = await call<{ recordings: CameraRecordingEntry[] }>(
      `/api/camera/recordings?${new URLSearchParams({ target, device_id: deviceId })}`);
    return body.recordings;
  }

  async cameraRecording(target: string, deviceId: string, id: string, copy?: string) {
    return picture(`/api/camera/recording?${new URLSearchParams({ target, device_id: deviceId, id, ...(copy ? { copy } : {}) })}`);
  }

  cameraRecordingUrl(target: string, deviceId: string, id: string) {
    return `/api/camera/recording?${new URLSearchParams({ target, device_id: deviceId, id })}`;
  }

  async cameraRecordingThumb(target: string, deviceId: string, id: string) {
    return picture(`/api/camera/recording/thumb?${new URLSearchParams({ target, device_id: deviceId, id })}`);
  }

  async cameraDeleteRecording(target: string, deviceId: string, id: string, copy?: string) {
    await call('/api/camera/recording/delete', { target, device_id: deviceId, id, ...(copy ? { copy } : {}) });
  }

  async cameraKeepRecording(target: string, deviceId: string, id: string, keep: boolean, copy?: string) {
    await call('/api/camera/recording/keep', { target, device_id: deviceId, id, keep, ...(copy ? { copy } : {}) });
  }

  async cameraMirror(target: string, deviceId: string) {
    return call<CameraMirrorInfo>(`/api/camera/mirror?${new URLSearchParams({ target, device_id: deviceId })}`);
  }

  async cameraSetMirror(target: string, deviceId: string, setting: string) {
    return call<CameraMirrorInfo>('/api/camera/mirror', { target, device_id: deviceId, setting });
  }

  async cameraTalk(target: string, deviceId: string, session: string, data: string, end = false) {
    await call('/api/camera/talk', { target, device_id: deviceId, session, data, end });
  }

  async cameraCast(target: string, deviceId: string, player: { target: string; device_id: string; channel: number }) {
    await call('/api/camera/cast', { target, device_id: deviceId, player_target: player.target,
      player_device_id: player.device_id, player_channel: player.channel });
  }

  async simulateEvent(target: string, input: { device_id?: string; address?: string; action: string }) {
    const { response, body } = await post('/api/devices/simulate-event', { target, ...input });
    if (!response.ok) throw new ApiError(body.error ?? 'The simulated event did not happen.', response.status, body.code);
  }

  async finishTvPairing(target: string, input: { address: string; code: string; name: string }) {
    const { response, body } = await post('/api/devices/pair-finish', { target, ...input });
    if (!response.ok) throw new ApiError(body.error ?? 'Pairing failed.', response.status, body.code);
  }

  async previewHandover(target: string, deviceId: string): Promise<HandoverPreview> {
    const response = await fetch(`/api/devices/handover?${new URLSearchParams({ target, device_id: deviceId })}`);
    const body = await response.json() as HandoverPreview & { error?: string; code?: string };
    if (!response.ok) throw new ApiError(body.error ?? 'The handover could not be prepared.', response.status, body.code);
    return body;
  }

  async handOverDevice(target: string, deviceId: string, to: string, keepAccess: boolean) {
    const { response, body } = await post('/api/devices/handover', { target, device_id: deviceId, to, keep_access: keepAccess });
    if (!response.ok) throw new ApiError(body.error ?? 'The device could not be handed over.', response.status, body.code);
  }

  async getControllerLog(target: string): Promise<{ runs: ControllerRun[]; tail: string | null }> {
    const response = await fetch(`/api/controller-log?${new URLSearchParams({ target })}`);
    const body = await response.json() as { runs?: ControllerRun[]; tail?: string | null; error?: string; code?: string };
    if (!response.ok) throw new ApiError(body.error ?? 'The run log could not be loaded.', response.status, body.code);
    return { runs: body.runs ?? [], tail: typeof body.tail === 'string' ? body.tail : null };
  }

  async setControllerLocation(id: string, location: string) {
    const { response, body } = await post('/api/controllers/location', { id, location: location.trim() || null });
    if (!response.ok) throw new ApiError(body.error ?? 'The location could not be saved.', response.status, body.code);
  }

  async addController(name: string) {
    const { response, body } = await post('/api/controllers/create', { name });
    if (!response.ok) throw new ApiError(body.error ?? 'Adding the controller failed.', response.status, body.code);
  }

  async addRealController(name: string): Promise<PairingOffer> {
    return call<PairingOffer>('/api/controllers/create', { name, real: true });
  }

  async newPairingCode(id: string): Promise<PairingOffer> {
    return call<PairingOffer>('/api/controllers/pairing-code', { id });
  }
}
