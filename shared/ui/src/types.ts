export type DeviceKind = 'lamp' | 'switch' | 'weather_station' | 'tv' | 'media_player';

/** A maintenance action running on the device's controller (reconnect, pairing, IR learning …). */
export interface DeviceJob {
  id: string;
  action: string;
  params: Record<string, unknown>;
  steps: string[];
  step: string;
  status: 'running' | 'done' | 'failed';
  error: string | null;
  started_at: number;
  finished_at: number | null;
}

/** What a signed-in user may do with a device: see it, or also control it. */
export type AccessLevel = 'view' | 'control';

/** Fields every controller reports for its devices. */
interface DeviceBase {
  id: string;
  name: string;
  online?: boolean;
  /** The signed-in user's level for this device, set by the central (admins: control). */
  access?: AccessLevel;
  /** False once the device was unpaired on its controller. */
  paired?: boolean;
  /** The running (or just finished) maintenance action, live from the controller. */
  job?: DeviceJob | null;
  /** A real device (found on the network and added to a controller), not a simulated one. */
  real?: boolean;
  /** An admin's free words on the device (on any of its channels), e.g. "Living room", "Christmas", "Empty house". */
  tags?: string[];
  /** A multi-channel device whose channels are shown as tiles of their own (an admin's choice). */
  split?: boolean;
  /** A camera with more lenses: where an admin put their pictures for everyone (each user may have their own). */
  camera_layout?: CameraLayout;
  /** A channel's own tile (`id` is "<device id>#<channel>"): the device it belongs to, and the channel. */
  parent_id?: string;
  channel_index?: number;
  /** A driver's mock added by an admin (a "real" device record on its controller, but no device behind it). */
  simulated?: boolean;
  /** A simulated device: what a person could do at it (its full view's "Simulation"), from its mock. */
  simulations?: { id: string; label: Record<string, string> }[];
  /** Its driver, e.g. "tuya". */
  driver?: string;
  /** Never switched by anyone (e.g. the plug the controller's own machine runs from). */
  protected?: boolean;
  /** Added before the controller heard it: it is tried when it first announces itself on the network. */
  waiting?: boolean;
  /** "wrong_key": it announced itself, but its key does not fit; "not_paired": the TV no longer trusts the controller. */
  problem?: 'wrong_key' | 'not_paired' | null;
}

/** What a smart plug measures right now; a value it does not measure is null. */
export interface DeviceMeter {
  power_w: number | null;
  voltage_v: number | null;
  current_ma: number | null;
}

export interface ActuatorDevice extends DeviceBase {
  kind: 'lamp' | 'switch';
  on: boolean | null;
  brightness?: number | null;
  meter?: DeviceMeter | null;
  /** A colour lamp or LED strip: its colour as #rrggbb (at full brightness). */
  color?: string;
  /** A built-in animation it runs by itself (id), or null for a steady colour. */
  effect?: string | null;
  /** The animation's speed, 1 (slow) - 100 (fast). */
  effect_speed?: number;
}

export interface WeatherReadings {
  temperature_c: number;
  humidity_percent: number;
  pressure_hpa: number;
  wind_speed_kmh: number;
  wind_direction_degrees: number;
  rainfall_mm_per_hour: number;
  measured_at: number;
}

export interface WeatherStationDevice extends DeviceBase {
  kind: 'weather_station';
  readings: WeatherReadings | null;
}

export type TvInput = 'tv' | 'hdmi1' | 'hdmi2' | 'hdmi3';

/** A TV controlled by the local controller over IR and/or HDMI-CEC. */
export interface TvDevice extends DeviceBase {
  kind: 'tv';
  on: boolean | null;
  volume: number | null;
  muted: boolean | null;
  channel: number | null;
  input: TvInput | null;
  last_key?: string;
  /** Remote keys shown on the medium widget (a setting on the controller). */
  quick_keys?: string[];
  /** IR is one-way: the state is the controller's estimate; CEC reports it. */
  state_source?: 'estimated' | 'reported';
  /** A real (Android) TV: the app in front, when it tells. */
  app?: string | null;
  /** The TV's own app list set by an admin: package name or link -> name. */
  custom_apps?: { app: string; name: string; icon?: string }[];
}

/** A speaker, a Cast dongle, a smart display or a speaker group (e.g. Google Cast): what plays is on its channels. */
export interface MediaPlayerDevice extends DeviceBase {
  kind: 'media_player';
  /** Something runs on it (an app is cast to it). */
  on: boolean | null;
}

export type Device = ActuatorDevice | WeatherStationDevice | TvDevice | MediaPlayerDevice;

/**
 * A command for one device. `on` and `brightness` are what the backend
 * understands today; `action` is the general form for device packages with
 * richer functions (remote-control buttons, drone actions …). The central
 * rejects actions it does not support yet.
 */
export type DeviceCommand =
  | { on: boolean; brightness?: never; action?: never }
  | { brightness: number; on?: never; action?: never }
  | { action: string; params?: Record<string, unknown>; on?: never; brightness?: never };

export type WidgetSize = 'small' | 'medium' | 'large';

export type AnalyticsRange = '24h' | '7d' | '30d';

/**
 * Aggregated device history, computed and stored by the device's local
 * controller and passed through by the central. One value per bucket
 * (null = no data); bucket starts are Unix seconds.
 */
export interface AnalyticsData {
  device_id: string;
  kind: string;
  range: AnalyticsRange;
  bucket_seconds: number;
  buckets: number[];
  series: Record<string, (number | null)[]>;
  stats: Record<string, number | null>;
  generated_at: number;
  /** A sensor's reports in the range, newest first: what it told and when ([channel, type, instance, value]). */
  log?: { ts: number; items: [number, string, number, unknown][] }[];
}

/** One setting as the controller describes it; labels come from the device package. */
export type SettingsField =
  | { id: string; type: 'number'; min: number; max: number; step: number; unit?: string; default: number }
  | { id: string; type: 'select'; options: string[]; default: string }
  | { id: string; type: 'multiselect'; options: string[]; default: string[] }
  | { id: string; type: 'boolean'; default: boolean }
  | { id: string; type: 'text'; max_length: number; default: string };

export type SettingValue = number | string | boolean | string[];

export interface SettingsSection {
  id: string;
  fields: SettingsField[];
}

export interface DeviceConnection {
  /** zigbee, rf433, cloud, ir, cec or ir_cec. */
  protocol: string;
  controller: 'edge' | 'cloud';
  address: string | null;
  paired: boolean;
  online: boolean;
  signal_dbm: number | null;
  last_seen: number | null;
  firmware: string | null;
  cec_osd_name?: string | null;
  state_source?: 'estimated' | 'reported';
}

export interface DeviceActionSpec {
  id: string;
  /** Ask before running it (it cannot be undone from here). */
  confirm?: boolean;
  /** Handled by the device package's own settings section, not the generic connection card. */
  custom?: boolean;
}

/** A device's settings as stored and validated by its local controller. */
export interface DeviceSettingsData {
  device_id: string;
  kind: string;
  sections: SettingsSection[];
  values: Record<string, SettingValue>;
  connection: DeviceConnection;
  actions: DeviceActionSpec[];
  /** Kind-specific data, e.g. a TV's keys with their IR codes. */
  extra: Record<string, unknown>;
  job: DeviceJob | null;
  updated_at: number | null;
}

export interface DeviceCommandState {
  id: string;
  edge_id: string;
  device_id: string;
  on?: boolean;
  brightness?: number;
  action?: string;
  params?: Record<string, unknown>;
  /** The controller's reason when the command failed, e.g. "not_learned". */
  error?: string;
  status: string;
  expires_at: number;
  created_at?: number;
}

/** What kind of machine runs a controller: any machine with Python can be one. */
export type MachineKind = 'pi' | 'pc' | 'mac' | 'linux' | 'unknown';

/** What a controller can connect to; null = could not be detected on this machine. */
export interface ControllerCapabilities {
  ethernet: boolean | null;
  wifi: boolean | null;
  bluetooth: boolean | null;
  zigbee: boolean | null;
  gpio: boolean | null;
  cec: boolean | null;
}

/** The machine a controller runs on, detected by the controller itself. */
export interface ControllerMachine {
  kind: MachineKind;
  /** E.g. "Raspberry Pi 5 Model B Rev 1.0", "ASRock B650 PG Lightning", "Mac14,2". */
  model: string | null;
  os: string | null;
  arch: string | null;
  /** Unix seconds when the machine itself started (not the controller software). */
  booted_at: number | null;
  memory_total_mb: number | null;
  memory_available_mb: number | null;
  /** The address on the home network. */
  local_ip: string | null;
  capabilities: ControllerCapabilities;
}

/** A controller's report about itself; only admins receive it. */
export interface ControllerSystem {
  version: string;
  platform: string;
  /** Unix seconds when the controller software started. */
  started_at: number;
  /** Null where the machine does not expose it (e.g. on a PC in DEV). */
  cpu_temp_c: number | null;
  disk_free_percent: number | null;
  disk_free_gb?: number | null;
  disk_total_gb?: number | null;
  /** A simulated controller (DEV): its devices are mocks, the machine data is of the machine it runs on. */
  simulated?: boolean;
  /** Absent from older controllers. */
  machine?: ControllerMachine;
  /** An installed controller (updated automatically by its central); absent: run from the source (DEV). */
  install?: { platform: string | null; runtime: string | null;
    /** Takes only releases signed by the maker (absent: a central from before signing). */
    signed_only?: boolean };
  /** The last or running automatic update. */
  update?: ControllerUpdate;
}

export interface ControllerUpdate {
  state: 'downloading' | 'installing' | 'restarting' | 'updated' | 'failed' | 'rolled_back';
  /** The version it is updating to (or went back from). */
  version: string | null;
  progress: number | null;
  error: string | null;
  /** After a release that did not start: the end of the controller's log, sent by the controller itself. */
  log?: string | null;
}

/** One run of a controller from its own log: when it started and until when it ran. */
export interface ControllerRun {
  started_at: number;
  /** Null: this is the current run. Otherwise the last sign of life (or the clean stop). */
  ended_at: number | null;
  booted_at: number | null;
  /** Stopped normally; false = it just went silent (power cut, machine switched off, crash). */
  clean: boolean;
}

export interface Controller {
  id: string;
  name: string;
  fixed: boolean;
  created_in_ui: boolean;
  /** Runs on a real machine with real devices only (no simulated ones). */
  real?: boolean;
  /** The controller running on the central's machine: a controller like the others, reachable from outside. */
  central?: boolean;
  online: boolean;
  /** Unix seconds of the last report; null if it never reported. */
  last_seen?: number | null;
  /** Null until the controller reports; absent for users without admin rights. */
  system?: ControllerSystem | null;
  /** Where the controller physically is, typed by an admin; admins only. */
  location?: string | null;
  devices: Device[];
  /** The user's grant on the whole controller (covers all its devices); null if only single devices. */
  access?: AccessLevel | null;
}

export interface AccountSummary {
  id: string;
  email: string;
  name: string;
  role: 'admin' | 'user';
  created_at: number;
}

/** An in-app notification; the UI words it from its kind and data in the current language. */
export interface AppNotification {
  id: string;
  kind: string;
  data: Record<string, string | null | undefined>;
  created_at: number;
  read: boolean;
}

export interface DashboardState {
  edges: Controller[];
  commands: DeviceCommandState[];
  /** Widget size chosen by the user, keyed "<target>/<device id>". */
  layout?: Record<string, WidgetSize>;
  /** The user's own arrangement of a camera's lenses ("<target>/<device id>"), over the admin's. */
  camera_layouts?: Record<string, CameraLayout>;
  preferences?: AccountPreferences;
  websocket_port: number;
  /** The signed-in user (the central sends the state per user). */
  account?: AccountSummary;
  notifications?: { unread: number; items: AppNotification[] };
  /** Open access requests: all of them for an admin, the user's own otherwise. */
  requests_pending?: number;
  /** Scenes the user can run (every device in them is under their control). */
  scenes?: SceneSummary[];
  /** Automations the central stopped for running too often (the user's own; an admin's: all). */
  blocked_automations?: { id: string; name: string; blocked_at: number; runs: number }[];
  /** Where the central role is and where to look for it if the connection breaks. */
  cluster?: ClusterInfo;
  /** The version the central runs, and the whole system's update (shown to everyone at the top). */
  software?: { version: string; update: SoftwareUpdate | null };
  /** Turned-on plugins the central should run but does not (yet): shown to everyone at the top. */
  plugin_notice?: PluginNotice[];
  /** "Hé, Perec" on the central's microphone: whether it listens (everyone sees it); admins also what it heard. */
  voice?: VoiceState;
  /** The voice satellites in the other rooms (everyone sees where they are and whether they listen). */
  satellites?: SatellitesState;
}

export interface SatelliteInfo {
  id: string;
  name: string;
  /** The tag its commands are about when no other room is named. */
  room: string;
  muted: boolean;
  simulated: boolean;
  /** no_plugins: the central lacks the wake word or the speech recognition plugin; checking: a wake-up is confirmed;
   * hearing: the command is being said. */
  state: 'connecting' | 'starting' | 'offline' | 'wrong_key' | 'no_plugins' | 'listening' | 'checking' | 'hearing' | 'answering' | 'muted';
  /** Admins only. */
  host?: string | null;
  port?: number | null;
  user_id?: string;
  model?: string | null;
  error?: string | null;
}

export interface SatellitesState {
  items: SatelliteInfo[];
  /** All of them at once. */
  muted: boolean;
}

export interface VoiceState {
  /** off; starting; listening; checking (a wake-up: Whisper checks it, then the command is heard); answering; muted
   * (anyone may mute it: the microphone is closed); unsupported; failed. */
  state: 'off' | 'starting' | 'listening' | 'checking' | 'answering' | 'muted' | 'unsupported' | 'failed';
  heard?: string | null;
  answer?: string | null;
  at?: number | null;
  error?: string | null;
  /** When "Hé, Perec" was last confirmed (to the user the voice acts as only): their chat opens. */
  woke_at?: number | null;
}

export interface SoftwareUpdate {
  /** scheduled: counting down to `at`; updating: the central restarts; finishing: the controllers follow; done. */
  state: 'scheduled' | 'updating' | 'finishing' | 'done';
  version: string;
  from?: string | null;
  /** Unix seconds when it starts (scheduled). */
  at?: number;
  started_at?: number;
  done_at?: number;
  /** Controllers not on the new version yet (finishing; done: those that did not make it in time). */
  waiting?: string[];
  /** The controllers (ids) that were online when it began: each has to come back on the new version. */
  expected?: string[];
}

/** One controller that can hold the central role. Everyone gets its port; admins also the rest. */
export interface ClusterNode {
  central_port: number;
  id?: string;
  /** Marked as a standby central: it keeps a copy of the central's data. */
  standby?: boolean;
  /** Unix seconds of its latest data copy (null for the central itself or without a copy). */
  replica_at?: number | null;
}

export interface ClusterInfo {
  /** Rises at every change of the central role. */
  epoch: number;
  nodes: ClusterNode[];
  /** Admins only: the controller holding the role, since when and why. */
  central?: string;
  since?: number | null;
  reason?: 'startup' | 'failover' | 'handover';
  /** The controller that held the role before (after a failover or handover). */
  previous?: string | null;
  /** Automatic takeover is on (needs three or more controllers). */
  automatic?: boolean;
  failover_seconds?: number;
}

export interface SceneSummary {
  id: string;
  name: string;
  /** How many devices the scene sets. */
  devices: number;
}

/** Account-level UI preferences stored by the central. */
export interface AccountPreferences {
  language?: 'hu' | 'en';
  /** The overview shows the controllers as cards (default) or as a network map. */
  overview_view?: 'cards' | 'map';
  /** Location (target) ids in display order. */
  location_order?: string[];
  /** Device ids in display order, per location. */
  device_order?: Record<string, string[]>;
}

export interface GeorgeHomeDataSource {
  /** `code`: the authenticator app's (or a backup) code, when the account has two-step sign-in. */
  login(username: string, password: string, code?: string): Promise<void>;
  logout(): Promise<void>;
  load(): Promise<DashboardState>;
  subscribe(onState: (state: DashboardState) => void, onError: (error: Error) => void): () => void;
  command(target: string, deviceId: string, command: DeviceCommand): Promise<DashboardState>;
  renameController(id: string, name: string): Promise<void>;
  renameDevice(target: string, deviceId: string, name: string): Promise<void>;
  addController(name: string): Promise<void>;
  /** Stores the widget size for a device; null returns to the device's default. */
  setWidgetSize(target: string, deviceId: string, size: WidgetSize | null): Promise<void>;
  /** Partial update of the account preferences; null removes one. */
  setPreferences(preferences: { [K in keyof AccountPreferences]?: AccountPreferences[K] | null }): Promise<void>;
  deleteController(id: string): Promise<void>;
  deleteDevice(target: string, deviceId: string): Promise<void>;
  /** Analytics of a device, queried from its local controller via the central. */
  getAnalytics(target: string, deviceId: string, range: AnalyticsRange): Promise<AnalyticsData>;
  /** Settings of a device, read from its local controller via the central. */
  getDeviceSettings(target: string, deviceId: string): Promise<DeviceSettingsData>;
  /** Saves settings on the controller; a 400 ApiError carries the field errors. */
  saveDeviceSettings(target: string, deviceId: string, values: Record<string, SettingValue>): Promise<DeviceSettingsData>;
  /** Starts a maintenance action on the controller; its progress arrives as the device's `job`. */
  runDeviceAction(target: string, deviceId: string, action: string, params?: Record<string, unknown>): Promise<DeviceSettingsData>;
}

/** Error from the central with its HTTP status, so the UI can explain it in the user's language. */
/** What an account's check shows with its refusal: where the maker sent its code ("verify_code"), or the captcha's
 * picture (a data URL) whose text it wants ("captcha_needed"). */
export interface AccountHint { sent_to?: string; captcha?: string }

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string,
    /** Field errors of a rejected settings save: field id -> error code. */
    readonly fieldErrors?: Record<string, string>,
    readonly hint?: AccountHint) {
    super(message);
  }
}

/** Where a camera's lenses' pictures are: a grid of `columns`, each lens at its column `x` and row `y`, `w` wide. */
export interface CameraLayout {
  columns: number;
  lenses: { channel: number; x: number; y: number; w: number }[];
}

/** Why a plugin cannot go on a controller (controller/plugins.py problems). */
export interface PluginReason {
  code: 'os' | 'os_version' | 'machine' | 'app' | 'no_package' | 'memory' | 'disk' | 'hardware' | 'plugin' | 'conflict' | string;
  detail: string | null;
}

/** A turned-on plugin the central should run but does not (yet). */
export interface PluginNotice {
  id: string;
  name: string;
  name_hu?: string | null;
  state: 'installing' | 'waiting' | 'no_internet' | 'not_possible';
  progress?: number | null;
  reasons: PluginReason[];
}
