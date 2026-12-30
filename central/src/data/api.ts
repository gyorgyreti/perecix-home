import type { RuleKind, StayingRule } from '../ruleMoves';
import type { AccessLevel, AccountSummary, CameraLayout, ControllerRun, GeorgeHomeDataSource, LiveValue, NightDimming, PluginReason, Screen, ScreenTile, ScreenTypeId } from '@george-home/shared-ui';

/** A new Screen: its name, type (aspect and grid) and background. */
export interface ScreenInput {
  name: string;
  type: ScreenTypeId;
  background: string;
}

/** The signed-in user's own account page data. */
export interface AccountDetails {
  user: AccountSummary;
  /** Two-step sign-in (TOTP): on or off, and the backup codes not used yet. */
  two_factor?: { enabled: boolean; backup_codes_left: number };
  notify_email: boolean;
  notify_push: boolean;
  /** Browsers of this user subscribed to push notifications. */
  push_subscriptions: number;
  /** The central's VAPID key, for subscribing a browser to push. */
  push_public_key: string;
  /** False: an admin has not set up email sending; emails only go to the DEV mock mailbox. */
  mail_enabled: boolean;
}

/** A device a controller can see on its network (or knows the key of), from `/api/devices/discover`. */
/** A controller on a new machine, waiting to be paired: the one-time code and the command to type there. */
export interface PairingOffer {
  id: string;
  name?: string;
  code: string;
  /** Unix seconds. */
  expires_at: number;
  command: string;
  /** What to paste into PowerShell on a Windows PC (null when the address cannot go into an installer). */
  windows_command?: string | null;
  base: string;
  /** False when the command points at this machine only (the UI was opened on localhost). */
  lan: boolean;
}

export interface DiscoveredDevice {
  driver: string;
  /** Connected by pairing (an Android TV shows a code), not with a key. */
  pairing?: boolean;
  /** The kind it becomes once added, when the controller already knows it ("tv"). */
  kind?: string;
  /** Reached over Bluetooth from the controller machine (no key, one click). */
  ble?: boolean;
  /** Heard through an ESPHome Bluetooth proxy (its name), not by the controller's own Bluetooth. */
  via?: string;
  /** Paired by pressing the device's own button first (a Hue Bridge), then connecting. */
  press_button?: boolean;
  /** What to do when adding this model, in English (its driver's model table); the Hungarian comes from the driver's
   * strings.hu.json by `model`. */
  setup?: string;
  /** The model's name in its driver's model table (for its texts). */
  model?: string;
  /** On the controller's simulated network (a driver's mock placed there by an admin, not a real device). */
  simulated?: boolean;
  /** A simulated device: what the user would read off the real one (its local key, its password, a TV's code). */
  hints?: { key?: string; password?: string; code?: string; tuya_id?: string; cloud_access_id?: string; cloud_secret?: string;
    /** A simulated device bound to its maker's account (e.g. a TP-Link ID): the account's e-mail address and password. */
    account_email?: string; account_password?: string; verify_code?: string };
  /** A simulated device: what a person could do at it now (e.g. press a Hue Bridge's button). */
  simulations?: SimulatedEvent[];
  /** The device's own id on its network (Tuya: the device id). */
  address: string;
  ip: string | null;
  version: string | null;
  first_seen: number | null;
  last_seen: number | null;
  /** Heard in the last minute or so. */
  visible: boolean;
  /** From the imported key file. */
  name: string | null;
  product: string | null;
  key_known: boolean;
  /** False for kinds this controller cannot manage yet (e.g. sensors). */
  supported: boolean;
  /** Set once it was added to this controller. */
  device_id: string | null;
  /** Another controller of the home manages it already: hand it over rather than connect it again. */
  managed_by?: { target: string; name: string; device_id: string };
  /** Not heard here, but added through the Tuya cloud account kept on the controller (a sleeping sensor). */
  cloud?: boolean;
  /** The Tuya app's scenes (a button each), a device of the kept cloud account. */
  scenes?: boolean;
}

export interface Discovery {
  driver_available: boolean;
  listening: boolean;
  devices: DiscoveredDevice[];
  /** The drivers whose mock this controller can add as a simulated device (older controllers send none). */
  simulators?: Simulator[];
  /** Contributed drivers: their devices are added by typing the address (older controllers send none). */
  manual?: ManualDriver[];
  /** The Tuya cloud account the controller keeps (never its secret): forgettable. */
  cloud_kept?: { access_id: string; region: string; simulated?: boolean };
}

/** A driver whose devices are added by their address (no discovery of its own). */
export interface ManualDriver {
  driver: string;
  name: string;
  kind: string;
  quality?: string;
}

/** A driver that can be simulated on a controller, with its models (from the driver's models.json). */
export interface Simulator {
  driver: string;
  name: string;
  kind: string;
  quality?: string;
  models: string[];
  /** The models that can speak a protocol version over the real local link (Tuya plugs), and the versions. */
  protocol_models?: string[];
  protocols?: string[];
}

export interface DeviceLabels {
  channel: number;
  /** The channel's own name; null: the driver's (or "1. csatorna"). Not for a single-channel device. */
  name?: string | null;
  tags: string[];
  /** Other names the assistant knows the channel by (at most 10); left out: unchanged. */
  aliases?: string[];
}

export interface SimulateDeviceInput {
  driver: string;
  model: string;
  name: string;
}

/** Something a person does at a simulated device (a button on it, its power), offered by its mock. */
export interface SimulatedEvent {
  id: string;
  label: Record<string, string>;
}

/** A simulated device put on the simulated network: found by the discovery, added through its pairing. */
export interface PlaceSimulatedInput {
  driver: string;
  model: string;
  /** A Shelly: the device is password protected with this. */
  password?: string;
  /** A Tuya plug: it speaks this protocol version over the real local link (encryption, session key). */
  protocol?: string;
}

export interface AddDeviceInput {
  /** A contributed driver's device, added by the address the user typed (Discovery.manual). */
  driver?: string;
  address: string;
  name: string;
  key?: string;
  protected?: boolean;
  /** Not heard now: added anyway, and tried when it first announces itself. */
  waiting?: boolean;
}

/** What handing a device to another controller would mean, from `/api/devices/handover`. */
export interface HandoverPreview {
  device_id: string;
  source: string;
  source_online: boolean;
  candidates: { target: string; name: string; online: boolean; eligible: boolean;
    reason: 'offline' | 'no_answer' | 'no_driver' | 'not_visible' | null }[];
  scenes: string[];
  automations: string[];
  /** Automations about the old controller itself: they stay with it. */
  controller_rules: string[];
  /** Users with access to this device (it moves with the device). */
  device_access: string[];
  /** Users who see it only through access to the whole old controller. */
  controller_access: string[];
}

/** One recording kept on a camera's controller (see shared/ui CameraRecording). */
export interface CameraRecordingEntry {
  id: string; at: number; seconds: number; kind?: 'manual' | 'event' | 'continuous'; event?: string | null; keep?: boolean;
  /** A copy on another controller (its name, `copy_target` its id); `mirrored`: copied to that controller. */
  copy?: string; copy_target?: string; mirrored?: string;
}

/** Where a camera's clips are copied to: the setting ("auto", "off", a controller id) and where they go now. */
export interface CameraMirrorInfo {
  setting: string; active: string | null; choices: { id: string; name: string; online: boolean }[];
}

export interface CatalogDevice {
  id: string;
  name: string;
  kind: string | null;
  /** A plug that measures its power. */
  metered?: boolean;
  /** A switch-kind device that is a light (a dimmer, a bulb): it has a brightness. */
  dimmable?: boolean;
  /** Its driver (its own words in the UI's language). */
  driver?: string | null;
  /** What an automation may set on it besides on/off. */
  features?: SettableFeature[];
  /** What a condition may watch on it: any channel's reading or state. */
  readings?: WatchableReading[];
  /** The signed-in user's level, where known (from the live state). */
  access?: AccessLevel | null;
  /** Its tags (any channel's). */
  tags?: string[];
  /** A multi-channel device's channels (access can be given to one of them). */
  channels?: { index: number; name?: string | null; tags?: string[]; events?: string[] }[];
  /** An air conditioner: what an automation may set on it (its own lists, the switches it has). */
  climate?: ClimateChoices;
  /** A baby swing: its own motion patterns and sound tracks (what an automation may choose while it runs). */
  swing?: { patterns?: string[]; tracks?: string[] };
}

export interface ClimateChoices {
  modes?: string[]; fan_modes?: string[]; swing_modes?: string[]; swing_horizontal_modes?: string[]; preset_modes?: string[];
  switches?: string[];
}

/** A controller with its devices' names, e.g. to request access to it. */
export interface CatalogController {
  target: string;
  name: string;
  online: boolean;
  devices: CatalogDevice[];
}

/** One grant: a whole controller (device_id null), one device, one channel ("<device id>#<n>") or a tag
 * (target "#tag", device_id the tag in lower case). */
export interface Grant {
  target: string;
  device_id: string | null;
  level: AccessLevel;
}

export interface AdminUser extends AccountSummary {
  grants: Grant[];
  pending_requests: number;
}

export type RequestStatus = 'pending' | 'approved' | 'rejected' | 'cancelled';

export interface AccessRequest {
  id: string;
  user_id: string;
  user_name: string;
  user_email: string;
  target: string;
  target_name: string;
  device_id: string | null;
  device_name: string | null;
  level: AccessLevel;
  message: string;
  status: RequestStatus;
  granted_level: AccessLevel | null;
  created_at: number;
  decided_at: number | null;
  decided_by_name: string | null;
}

/** A message in the mock mailbox, with its sending state. */
export interface MailMessage {
  id: string;
  to_email: string;
  subject: string;
  body: string;
  created_at: number;
  status: 'mock' | 'queued' | 'sent' | 'failed';
  error: string | null;
  attempts: number;
}

export type MailProvider = 'off' | 'gmail' | 'icloud' | 'outlook' | 'yahoo' | 'gmx' | 'custom';
export type MailSecurity = 'starttls' | 'ssl' | 'none';

/** The central's email sending account (admin only); the password is never sent back. */
export interface MailSettingsData {
  settings: {
    provider: MailProvider;
    host?: string;
    port?: number;
    security?: MailSecurity;
    username?: string;
    from_email?: string;
    from_name?: string;
    public_url?: string;
  };
  has_password: boolean;
  default_public_url: string;
  /** Real sending is paused (e.g. during automated tests) until this time; new mail stays in the mock mailbox. */
  held_until: number | null;
  status: {
    last_ok_at: number | null;
    last_error: string | null;
    last_error_at: number | null;
    queued: number;
    failed: number;
    sent: number;
  };
}

export interface MailSettingsInput {
  provider: MailProvider;
  email?: string;
  host?: string;
  port?: number;
  security?: MailSecurity;
  username?: string;
  password?: string;
  from_email?: string;
  from_name?: string;
  public_url?: string;
}

/** A device's desired state in a scene or automation; brightness only for a lamp that is on. */
export interface DesiredState {
  on: boolean;
  brightness?: number;
  /** A media player that is on: what it plays (an http(s) address, or the controller's own "chime:<name>"). */
  play?: { url: string; title?: string };
  /** A media player's volume (0-100), set before it plays. */
  volume?: number;
  /** An air conditioner that is on: its mode and target temperature (both optional: unchanged). */
  mode?: 'auto' | 'cool' | 'dry' | 'fan_only' | 'heat';
  target_temperature?: number;
  /** An air conditioner that is on: its fan, louvres, preset (choices from its own lists) and switches; left out:
   * unchanged. */
  fan_mode?: string;
  swing_mode?: string;
  swing_horizontal_mode?: string;
  preset_mode?: string;
  display_light?: boolean;
  quiet?: boolean;
  fresh_air?: boolean;
  xfan?: boolean;
  ionizer?: boolean;
  /** A baby swing that already runs (an automation never switches it on or starts it: safety): its pattern,
   * speed, sound, track, volume, and `moving: false` to stop its motion; left out: unchanged. */
  moving?: false;
  pattern?: string;
  speed?: number;
  sound?: boolean;
  track?: string;
}

export interface DeviceAction {
  type: 'device';
  target: string;
  device_id: string;
  state: DesiredState;
}

/** Every device (channel) carrying a tag, on or off; which ones is decided when it runs. */
export interface TagAction {
  type: 'tag';
  tag: string;
  state: { on: boolean };
}

export type SceneAction = DeviceAction | TagAction | SettingAction;

export interface Scene {
  id: string;
  name: string;
  actions: SceneAction[];
  owner_id: string;
  owner_name: string;
  /** Made by an admin for everyone: shows for each user who can control all its devices. */
  shared: boolean;
  /** The viewer's own scene. */
  mine: boolean;
  /** The viewer can run it (it is theirs or shared, and they control every device in it). */
  runnable: boolean;
  /** The AI connection that proposed it (approved by its owner). */
  ai_source?: string | null;
  created_at: number;
  updated_at: number;
}

export type TriggerProperty = 'on' | 'online' | 'brightness' | 'temperature_c' | 'humidity_percent' | 'pressure_hpa'
  | 'wind_speed_kmh' | 'rainfall_mm_per_hour' | 'power_w' | 'room_temperature_c' | 'in_range';

/** When an automation runs. Days: 0 = Monday … 6 = Sunday. */
export type AutomationTrigger =
  | { type: 'time'; at: string; days: number[] }
  | { type: 'sun'; event: 'sunrise' | 'sunset'; offset_minutes: number; days: number[] }
  | { type: 'device'; target: string; device_id: string; property: TriggerProperty; operator: 'eq' | 'gt' | 'lt';
      value: boolean | number; for_minutes: number; days: number[]; schedule?: WeekSchedule | null }
  /** Any channel's reading or state (a socket of a strip, a sensor, a cover's state): watchable_features. */
  | { type: 'reading'; target: string; device_id: string; channel: number; capability: string; instance: number; property: string;
      operator: 'eq' | 'ne' | 'gt' | 'lt'; value: boolean | number | string; for_minutes: number; days: number[];
      schedule?: WeekSchedule | null }
  /** A button pressed (a Shelly input's single, double, triple or long press…) on a device's channel. */
  | { type: 'event'; target: string; device_id: string; channel: number; event: string; days: number[]; schedule?: WeekSchedule | null }
  | { type: 'controller'; target: string; for_minutes: number; days: number[]; schedule?: WeekSchedule | null }
  /** A controller's own health (admins only): CPU temperature or free disk space against a threshold. */
  | { type: 'system'; target: string; property: SystemProperty; operator: 'gt' | 'lt'; value: number; for_minutes: number; days: number[];
      schedule?: WeekSchedule | null };

/** The hours of the week a condition may start an automation in: {"0".."6": [hours 0-23]} (0: Monday; 8 is 8:00-9:00). */
export type WeekSchedule = Record<string, number[]>;

export type SystemProperty = 'cpu_temp_c' | 'disk_free_percent';

/** One feature of a device an automation may set (a setting, a button, a light's effect), as the device reported it. */
export interface SettableFeature {
  channel: number; capability: string; instance: number;
  /** The property set ("value", a light's "effect"); null: a button, pressed. */
  property: string | null;
  kind: 'bool' | 'number' | 'enum' | 'color' | 'text' | 'press' | 'action';
  /** An action without arguments (a button's press, a cover's open, a vacuum's start); property is null then. */
  action?: string;
  label?: string | null; channel_name?: string | null;
  min?: number | null; max?: number | null; step?: number | null; unit?: string | null;
  values?: string[]; titles?: Record<string, string>;
  /** An effect: "steady" (no effect) may be chosen too (value null). */
  steady?: boolean; confirm?: boolean;
  /** An action's arguments (kind "action"): a TV's key or app, a text, a channel, a position, an address. */
  args?: ActionArgument[];
}

/** One argument of an action as an automation gives it. */
export interface ActionArgument {
  name: string; type: 'enum' | 'number' | 'text';
  values?: string[] | null; titles?: Record<string, string>; min?: number; max?: number; step?: number;
  /** It may be left empty (an argument added later). */
  optional?: boolean;
}

/** One reading or state of a device a condition may watch (on/off, a number, a choice, a text), as it reported it. */
export interface WatchableReading {
  channel: number; capability: string; instance: number; property: string;
  kind: 'bool' | 'number' | 'enum' | 'text';
  label?: string | null; channel_name?: string | null; unit?: string | null;
  values?: string[]; titles?: Record<string, string>;
}

/** One feature of a device set to a value, or a button pressed (Home Assistant's number, select, switch, button). */
export interface SettingAction {
  type: 'setting'; target: string; device_id: string; channel: number; capability: string; instance: number;
  property: string | null; value?: boolean | number | string | null;
  /** The action when property is null (default: a button's press). */
  action?: string;
  /** Its arguments ({"key": "home"}, {"app": "netflix"}, {"text": "…"}). */
  args?: Record<string, string | number>;
}

export type AutomationAction =
  | DeviceAction
  | TagAction
  | SettingAction
  | { type: 'scene'; scene_id: string }
  /** "self": the automation's owner; admins may also notify the admins or chosen users. */
  | { type: 'notify'; recipients: 'self' | 'admins' | string[]; message: string; camera?: { target: string; device_id: string } | null }
  /** Waits before the next action: an amount of seconds, minutes or hours. */
  | { type: 'wait'; amount: number; unit: 's' | 'min' | 'h' }
  /** Waits until a date and time of the central's clock ("YYYY-MM-DDTHH:MM"). */
  | { type: 'wait_until'; at: string };

export interface Automation {
  id: string;
  name: string;
  enabled: boolean;
  trigger: AutomationTrigger;
  actions: AutomationAction[];
  owner_id: string;
  owner_name: string;
  mine: boolean;
  last_run_at: number | null;
  last_ok: boolean | null;
  created_at: number;
  /** Set by its owner when it forms a loop: at most this many runs a minute. */
  loop_limit?: number | null;
  /** When the central stopped it for running too often. */
  blocked_at?: number | null;
  /** The AI connection that proposed it (approved by its owner). */
  ai_source?: string | null;
  /** The other automations it forms a loop with (enabled ones). */
  loop?: string[];
}

export interface RunResult {
  type: 'device' | 'scene' | 'notify' | 'wait';
  ok: boolean;
  error?: string;
  name?: string;
  target?: string;
  device_id?: string;
  changed?: boolean;
}

export interface AutomationRun {
  id: string;
  source: 'scene' | 'automation';
  source_id: string;
  name: string;
  started_at: number;
  /** A user's name, or "trigger" when the automation's trigger started it. */
  started_by: string;
  ok: boolean;
  results: RunResult[];
}

export interface AutomationsData {
  scenes: Scene[];
  automations: Automation[];
  runs: AutomationRun[];
  location: { latitude: number; longitude: number };
  sun: { sunrise: number | null; sunset: number | null };
  /** Only admins set the central's location. */
  can_edit_location: boolean;
  /** The central's clock: "wait until" times are in its time zone. */
  timezone?: { offset: string; now: string };
}

export interface SceneRunResult {
  ok: boolean;
  results: RunResult[];
}

export type SceneInput = { id?: string; name: string; actions: SceneAction[]; shared?: boolean };
export type AutomationInput = {
  id?: string; name: string; enabled: boolean; trigger: AutomationTrigger; actions: AutomationAction[];
  /** At most this many runs a minute (1-100), when it forms a loop. */
  loop_limit?: number | null;
};

/** `needed`: nobody has an account yet; `installed`: a home of its own (the Raspberry Pi image), not a dev setup. */
export interface SetupState { needed: boolean; installed: boolean }

export interface RegistrationData {
  email: string;
  password: string;
  name?: string;
  language?: string;
}

export interface AccessItem {
  target: string;
  device_id: string | null;
}

/** Everything the central's UI needs: the shared data source plus accounts, permissions and notifications. */
/** Remote access through the relays (admins). */
export interface RemoteAccess {
  /** The installation has relays configured. */
  available: boolean;
  enabled: boolean;
  /** https://<random name>.<domain>: given by the relays at the first registration, never chosen here. */
  url: string | null;
  /** When the address was issued (unix seconds). */
  since: number | null;
  relays: { name: string; connected: boolean; idle: number; error: string | null; since: number | null }[];
}

/** Bytes through the relays: down = from the home to the browser, up = from the browser to the home. */
export interface TrafficTotal { down: number; up: number; connections: number }

/** Remote traffic of the home, counted by the relays (not by the Pi, so it cannot be changed from the home). */
export type RemoteUsage = { registered: false } | {
  registered: true;
  /** When the relays were asked (unix seconds). */
  measured_at: number;
  month: TrafficTotal;
  today: TrafficTotal;
  /** The last 30 local days, oldest first. */
  days: { date: string; down: number; up: number }[];
  /** The last 60 minutes, oldest first; `start` in unix seconds (the relays keep these in memory only). */
  minutes: { start: number; down: number; up: number }[];
  /** Each relay's share of this month; `ok` false: its numbers are missing from the totals. */
  relays: { name: string; ok: boolean; error: string | null; down: number; up: number }[];
};

/** Live connection to the central: lost while the central role moves to another controller. */
export type ConnectionStatus = 'live' | 'searching';

export type EventKind = 'device' | 'automation' | 'account' | 'admin' | 'system' | 'ai';

/** One entry of the event log (event_log.py). */
export interface EventEntry {
  id: number;
  at: number;
  kind: EventKind;
  action: string;
  ok: boolean;
  actor_id: string | null;
  actor: string;
  /** ui, remote (through the relay), api (a personal API token), automation */
  source: string;
  ip: string | null;
  target: string | null;
  target_name: string | null;
  device_id: string | null;
  device_name: string | null;
  details: Record<string, unknown>;
}

export interface EventFilter {
  kind?: EventKind;
  actor?: string;
  device?: string;
  since?: number;
  failed?: boolean;
  before?: number;
}

export interface EventPage {
  events: EventEntry[];
  next: number | null;
  /** Who appears in the log (the first page only). */
  actors?: { id: string | null; name: string }[];
}

/** The assistant's answer to one turn (POST /api/v1/assist). */
export interface AssistAnswer {
  conversation_id: string;
  text: string;
  intent: string | null;
  /** False when the sentence was not recognized at all (the chat may hand it to the user's AI). */
  understood?: boolean;
  targets: { controller: string; device_id: string; channel: number; name: string }[];
  results: { controller?: string; device_id?: string; channel?: number; name: string; ok: boolean; error?: string }[];
  /** Buttons when it asks back ("which one?", "did you mean?") or offers examples ("say:<sentence>"). */
  choices: { id: string; label: string }[];
  /** Device pages to offer (a protected device it would not switch). */
  links: { label: string; controller: string; device_id: string; channel: number }[];
}

export interface AssistRequest {
  text?: string;
  choice?: string;
  language: 'hu' | 'en';
  conversation_id?: string;
}

/** What the assistant offers while typing: sentences it understands, made from the user's own home. */
export interface AssistSuggestions {
  suggestions: { text: string; kind: 'command' | 'question' }[];
  examples: string[];
}

/** What a Home Assistant's backup holds: read by the central, its devices' keys stay there. */
export interface ImportedHome {
  id: string;
  name: string | null;
  rooms: string[];
  /** With a `reason` its user has to add it; without one the central can (by its index here). */
  devices: { name: string; room: string | null; integration: string; reason?: string }[];
  /** Its scenes and automations: the ones to be tried after the devices, and the ones that surely stay, with the reason. */
  rules: { moves: { kind: RuleKind; name: string }[]; left: StayingRule[] };
}

/** What became of them: `notes` are the codes of small differences (ruleMoves.ts). */
export interface BroughtRules {
  moved: { kind: RuleKind; name: string; notes: string[]; enabled: boolean }[];
  left: StayingRule[];
}

/** look: on the internet; stick: on a USB stick; seen: the last result was read; daily: look by itself or not. */
export type HomeUpdateAction = 'look' | 'install' | 'stick' | 'stick/install' | 'seen' | 'daily';

export type HomeUpdateState = { installed: false } | {
  installed: true;
  version: string;
  /** Whether this release knows the maker's keys: without them it takes no update. */
  signed: boolean;
  daily: boolean;
  available: { version: string; size: number } | null;
  /** This very version was tried here and did not work. */
  failed_before: boolean;
  /** How the last look on the internet ended: null not yet, "ok", or why not. */
  looked: string | null;
  download: { version: string; progress: number } | null;
  failure: string | null;
  phase: 'asked' | 'checking' | 'installing' | 'stopping' | 'trying' | 'back' | null;
  to: string | null;
  stick: { state: 'looking' | 'controllers' | 'found' | 'none'; version?: string; code?: string } | null;
  result: { state: 'updated' | 'went_back' | 'refused' | 'interrupted'; version?: string; previous?: string; code?: string } | null;
};

export interface CentralApi extends GeorgeHomeDataSource {
  /** The assistant (no language model: the home's own sentences); the same rights as the web UI. */
  assist?(request: AssistRequest): Promise<AssistAnswer>;
  assistSuggestions?(language: 'hu' | 'en'): Promise<AssistSuggestions>;
  /** The signed-in user's own Screens (nobody else's, an admin's neither). */
  listScreens?(): Promise<Screen[]>;
  createScreen?(input: ScreenInput): Promise<string>;
  updateScreen?(id: string, change: { name?: string; background?: string; tile_style?: 'frosted' | 'clear'; locked?: boolean; night?: NightDimming | null }): Promise<void>;
  deleteScreen?(id: string): Promise<void>;
  /** The whole layout at once (inside the grid, no overlap, only devices the user may see). */
  saveScreenTiles?(id: string, tiles: ScreenTile[]): Promise<void>;
  /** Admins: how many live video tiles a Screen may have. */
  getScreenSettings?(): Promise<{ live_limit: number }>;
  setScreenSettings?(settings: { live_limit: number }): Promise<{ live_limit: number }>;
  /** A picture for the Screen's background (PNG, JPEG, WebP, at most 3 MB): kept, and the background value it
   * gets ("image:<id>") is returned; it becomes the background when the Screen is saved with it. */
  uploadScreenBackground?(id: string, file: Blob): Promise<string>;
  screenImageUrl?(imageId: string): string;
  /** Admins, from the home network: a Home Assistant's backup (.tar), read while it is sent and not stored. */
  readHomeBackup?(file: Blob, onProgress?: (share: number) => void): Promise<ImportedHome>;
  /** The home that the boot drive brought over when it changed this machine's Home Assistant for this one, if any. */
  waitingHome?(): Promise<ImportedHome | null>;
  /** One of its devices onto a controller, with its name and its room as a tag. */
  importHomeDevice?(id: string, index: number, target: string): Promise<void>;
  /** Its scenes and automations, after the devices they use; asked again, nothing is made twice. */
  bringHomeRules?(id: string): Promise<BroughtRules>;
  endHomeImport?(id: string): Promise<void>;
  /** Calls back on every change of the live connection; returns the unsubscribe function. */
  watchConnection?(onChange: (status: ConnectionStatus) => void): () => void;
  /** Admins: a controller on another machine (Mac, PC, Pi), paired with a one-time code. */
  addRealController?(name: string): Promise<PairingOffer>;
  newPairingCode?(id: string): Promise<PairingOffer>;
  /** Admins: real devices a controller sees, adding them, and handing one to another controller. */
  /** `listen`: seconds the controller listens afresh first (only what it hears then counts as visible). */
  discoverDevices?(target: string, listen?: number): Promise<Discovery>;
  importDeviceKeys?(target: string, entries: unknown[]): Promise<{ imported: number; skipped: number }>;
  /** The controller fetches the account's device keys from the Tuya cloud (the secret is not stored). */
  cloudDeviceKeys?(target: string, credentials: { access_id: string; access_secret: string; region: string; keep?: boolean }): Promise<{ imported: number; skipped: number; adopted?: number; kept?: boolean }>;
  /** The controller forgets the Tuya cloud account it kept. */
  cloudForget?(target: string): Promise<void>;
  addDevice?(target: string, input: AddDeviceInput): Promise<void>;
  /** Admins: a device's tags and its channels' names (a single-channel device: channel 1, tags only). */
  setDeviceLabels?(target: string, deviceId: string, channels: DeviceLabels[], split?: boolean): Promise<void>;
  /** Admins: a driver's mock as a simulated device on the controller (to try a device without having it). */
  simulateDevice?(target: string, input: SimulateDeviceInput): Promise<void>;
  /** A dragged colour or brightness: fire and forget (the final value goes as a command). */
  liveDevice?(target: string, deviceId: string, value: LiveValue): void;
  /** Admins: a simulated device onto the controller's simulated network (found and paired like a real one). */
  placeSimulatedDevice?(target: string, input: PlaceSimulatedInput): Promise<void>;
  /** Admins: a simulated device taken off the simulated network (not added). */
  unplaceSimulatedDevice?(target: string, address: string): Promise<void>;
  /** Admins: a person's action at a simulated device (added: `device_id`; on the simulated network: `address`). */
  simulateEvent?(target: string, input: { device_id?: string; address?: string; action: string }): Promise<void>;
  /** A camera's picture now (from its controller, never stored by the central). */
  cameraSnapshot?(target: string, deviceId: string): Promise<Blob>;
  /** The pictures a camera's controller kept at its events, newest first. */
  cameraEvents?(target: string, deviceId: string): Promise<{ id: string; at: number; event: string }[]>;
  /** One kept event picture. */
  cameraEventPicture?(target: string, deviceId: string, id: string): Promise<Blob>;
  /** A camera's picture of about this width (its smaller picture for a tile). */
  cameraSnapshotSized?(target: string, deviceId: string, width?: number): Promise<Blob>;
  /** A camera's live video: fragmented MP4 as it comes. */
  cameraLive?(target: string, deviceId: string, signal: AbortSignal): Promise<Response>;
  /** The camera's own recording (SD card, NVR) from a moment, as fMP4 like the live video. */
  cameraReplay?(target: string, deviceId: string, start: number, signal: AbortSignal): Promise<Response>;
  /** What the camera holds of its own recordings: the range, or null. */
  cameraStorage?(target: string, deviceId: string): Promise<{ from: number; until: number } | null>;
  cameraRecordings?(target: string, deviceId: string): Promise<CameraRecordingEntry[]>;
  /** `copy`: the controller a copy is on (CAM-H5: clips mirrored to another controller). */
  cameraRecording?(target: string, deviceId: string, id: string, copy?: string): Promise<Blob>;
  /** A recording's own address, for a video to play it as it comes (the central reads it from the controller by ranges). */
  cameraRecordingUrl?(target: string, deviceId: string, id: string): string;
  /** A recording's small picture (its first frame), for the list of events. */
  cameraRecordingThumb?(target: string, deviceId: string, id: string): Promise<Blob>;
  cameraDeleteRecording?(target: string, deviceId: string, id: string, copy?: string): Promise<void>;
  /** Where a camera's clips are copied to (another controller), and setting it ("auto", "off", a controller id). */
  cameraMirror?(target: string, deviceId: string): Promise<CameraMirrorInfo>;
  cameraSetMirror?(target: string, deviceId: string, setting: string): Promise<CameraMirrorInfo>;
  /** A recording kept for good (or not): the limits never delete a kept one. */
  cameraKeepRecording?(target: string, deviceId: string, id: string, keep: boolean, copy?: string): Promise<void>;
  /** Sound for a camera's speaker (mu-law, base64) in pieces of one session. */
  cameraTalk?(target: string, deviceId: string, session: string, data: string, end?: boolean): Promise<void>;
  /** A camera's live video on a media player (Cast). */
  cameraCast?(target: string, deviceId: string, player: { target: string; device_id: string; channel: number }): Promise<void>;
  /** A TV the controller sees shows its pairing code (a simulated TV's code comes back: it has no screen). */
  startTvPairing?(target: string, address: string): Promise<{ simulated_code?: string } | void>;
  /** The code from the TV: the controller pairs and adds the TV. */
  finishTvPairing?(target: string, input: { address: string; code: string; name: string }): Promise<void>;
  previewHandover?(target: string, deviceId: string): Promise<HandoverPreview>;
  handOverDevice?(target: string, deviceId: string, to: string, keepAccess: boolean): Promise<void>;
  /**
   * Admins: the controller's own run log (when it was on), loaded from the controller, and the end of its
   * log file when it is an installed controller (secrets masked there).
   */
  getControllerLog?(target: string): Promise<{ runs: ControllerRun[]; tail: string | null }>;
  /** Admins: where the controller physically is; empty clears it. */
  setControllerLocation?(id: string, location: string): Promise<void>;
  /** Admins: whether a controller keeps a copy of the central's data and may take over. */
  setStandby?(id: string, standby: boolean): Promise<void>;
  /** Admins: hands the central role to a standby controller; the page then moves to it by itself. */
  handover?(id: string): Promise<{ central: string; central_port: number }>;
  getRemoteAccess?(): Promise<RemoteAccess>;
  setRemoteAccess?(settings: { enabled: boolean }): Promise<RemoteAccess>;
  /** A new random address; the old one stops for good. */
  rotateRemoteAccess?(): Promise<RemoteAccess>;
  /** Remote traffic as counted by the relays. */
  getRemoteUsage?(): Promise<RemoteUsage>;
  /** Admins: the event log (who did what and when), newest first; `before` pages to the older ones. */
  getEvents?(filter: EventFilter): Promise<EventPage>;
  register(data: RegistrationData): Promise<void>;
  /** Asked before sign-in: whether this is a new home without an account, and whether it is an installed home. */
  getSetup?(): Promise<SetupState>;
  /** The first account of a new home, its admin; signs in too. */
  setUp?(data: RegistrationData & { timezone?: string; now?: number }): Promise<void>;
  /** An admin's browser tells the time: an installed home without internet has no other way to know it. */
  tellTime?(now: number): Promise<void>;
  /** Where a camera's lenses' pictures are: the user's own ("mine"), or an admin's for everyone ("home"); null removes it. */
  setCameraLayout?(target: string, deviceId: string, layout: CameraLayout | null, scope: 'mine' | 'home'): Promise<void>;
  /** Admins: a TV's own app list (package name or link -> name). */
  setDeviceApps?(target: string, deviceId: string, apps: { app: string; name: string; icon?: string }[]): Promise<void>;
  /** Two-step sign-in: a new secret for the authenticator app (asks the current password again). */
  setupTwoFactor?(currentPassword: string): Promise<{ secret: string; uri: string }>;
  /** Turns it on with the app's first code -> the backup codes, shown this once. */
  enableTwoFactor?(code: string): Promise<{ backup_codes: string[] }>;
  disableTwoFactor?(currentPassword: string): Promise<void>;
  /** Admins: turns a user's two-step sign-in off (a lost phone). */
  resetTwoFactor?(userId: string): Promise<void>;
  /** A forgotten password: a one-time link goes to the account's email (the same answer when there is none). */
  forgotPassword?(email: string, language?: string): Promise<void>;
  /** Sets the new password with the link's token; every session of the account ends. */
  resetPassword?(token: string, password: string): Promise<void>;
  getAccount(): Promise<AccountDetails>;
  updateProfile(data: { name?: string; email?: string; current_password?: string }): Promise<AccountSummary>;
  changePassword(currentPassword: string, newPassword: string): Promise<void>;
  /** The user's personal API tokens for /api/v1 (never the token itself). */
  listApiTokens?(): Promise<ApiToken[]>;
  /** A new token; the token itself comes only in this answer. */
  /** An AI token ("ai") lasts `days` (default 90), narrowed by its `options`. */
  createApiToken?(name: string, scope: ApiToken['scope'], extra?: AiTokenExtra): Promise<{ token: string; record: ApiToken }>;
  renewApiToken?(id: string, days?: number): Promise<void>;
  /** The central's microphone ("Hé, Perec"): anyone signed in mutes it and turns it back on. */
  setVoiceMuted?(muted: boolean): Promise<void>;
  /** The voice satellites: anyone signed in mutes one (or, without an id, all of them); the rest is the admins'. */
  setSatelliteMuted?(muted: boolean, id?: string): Promise<void>;
  addSatellite?(input: SatelliteInput): Promise<void>;
  updateSatellite?(id: string, changes: Partial<Pick<SatelliteInput, 'name' | 'room' | 'user_id'>>): Promise<void>;
  removeSatellite?(id: string): Promise<void>;
  /** A simulated one: a sentence said beside it (`others`: the other simulated ones hear it from afar); its link broken. */
  sayToSatellite?(id: string, text: string, others: boolean): Promise<void>;
  dropSatellite?(id: string): Promise<void>;
  /** Admins: a sample sentence in a Piper voice and speed on the central's speaker (before saving them). */
  tryVoice?(values: { voice: string; speed: string }): Promise<void>;
  /** Admins: an installed home's own update (`installed: false` in a development setup), and what they may ask of it. */
  getHomeUpdate?(): Promise<HomeUpdateState>;
  homeUpdate?(action: HomeUpdateAction, on?: boolean): Promise<HomeUpdateState>;
  /** Admins: the release's plugins, on or off, and per controller where each is and why not. */
  getPlugins?(): Promise<PluginInfo[]>;
  /** The full licence text of a plugin. */
  getPluginLicence?(id: string): Promise<string>;
  /** Turns a plugin on: `accept` its licence (at the first install), `withRequirements` the plugins it needs too. */
  enablePlugin?(id: string, accept: boolean, withRequirements: boolean): Promise<PluginInfo[]>;
  disablePlugin?(id: string): Promise<PluginInfo[]>;
  setPluginSettings?(id: string, values: Record<string, PluginSettingValue>): Promise<PluginInfo[]>;
  /** Admins: every device's functions with their AI levels. */
  getAiPolicy?(): Promise<AiPolicyOverview>;
  setAiPolicy?(input: AiPolicyInput): Promise<void>;
  /** The user decides what their AI asked (approved: done now, with the user's own rights). */
  /** `data`: a proposed scene or automation as the user edited it before saving. */
  decideAiApproval?(id: string, approve: boolean, data?: unknown): Promise<AiApproval>;
  /** Admins: the switches for every AI (whether an AI may propose scenes and automations). */
  setAiOptions?(options: Partial<AiOptions>): Promise<{ options: AiOptions }>;
  /** The emergency stop: the user's AI connections (`everyone`, admins: every user's). */
  setAiStop?(on: boolean, everyone?: boolean): Promise<{ stopped: AiStopped }>;
  revokeApiToken?(id: string): Promise<void>;
  /** Whether the phone's way works now (remote access on and connected) and the MCP's address on the internet. */
  getAiRemote?(): Promise<AiRemote>;
  /** The wizard's choices, offered on the consent page when the app signs in. */
  prepareAiSignIn?(choice: { read_only: boolean; camera: boolean; name: string }): Promise<void>;
  /** An AI app's sign-in request, for the consent page. */
  getAiSignIn?(id: string): Promise<AiSignInRequest>;
  /** The user lets the app in or not: where the browser goes back to (the app). */
  decideAiSignIn?(id: string, choice: { allow: boolean; read_only?: boolean; camera?: boolean; name?: string }): Promise<{ redirect: string }>;
  /** The user's own AI in the chat: its settings (never the key itself). */
  getAiChat?(): Promise<AiChatSettings>;
  saveAiChat?(input: AiChatInput): Promise<AiChatSettings>;
  /** Whether the key (or a local model's address) works: the provider's models. */
  checkAiChat?(input: AiChatInput): Promise<{ models: string[] }>;
  setAiChatMode?(mode: AiChatMode): Promise<AiChatSettings>;
  removeAiChat?(): Promise<void>;
  /** Starts downloading the Copilot runtime on the central. */
  prepareCopilot?(): Promise<void>;
  askAiChat?(text: string, language: 'hu' | 'en', conversationId?: string): Promise<AiChatAnswer>;
  /** What the user's AI connections did since a moment (seconds): shown in the chat. */
  getAiActivity?(since: number): Promise<AiActivityEvent[]>;
  /** What the central's microphone heard from this user and answered after `since` (unix seconds): the chat shows it. */
  getVoiceTurns?(since: number): Promise<{ turns: VoiceTurn[]; cleared_at: number | null }>;
  /** Deletes assistant conversations: one's own (or, admins, `userId`'s); `one`: a single sentence and its answer
   * (`turnId`: a spoken one), and everything the AI may remember of it. */
  forgetAssistant?(options: { userId?: string; one?: boolean; turnId?: string }): Promise<void>;
  /** Admins: a real device's diagnostics report from its controller. */
  getDeviceDiagnostics?(target: string, deviceId: string): Promise<unknown>;
  setNotificationChannels(channels: { email?: boolean; push?: boolean }): Promise<AccountDetails>;
  subscribePush(subscription: PushSubscriptionJSON): Promise<AccountDetails>;
  unsubscribePush(endpoint: string): Promise<AccountDetails>;
  sendTestNotification(): Promise<void>;
  getMailbox(): Promise<MailMessage[]>;
  markNotificationsRead(ids: string[] | 'all'): Promise<void>;
  getCatalog(): Promise<CatalogController[]>;
  getOwnRequests(): Promise<AccessRequest[]>;
  requestAccess(items: AccessItem[], level: AccessLevel, message: string): Promise<AccessRequest[]>;
  cancelRequest(id: string): Promise<void>;
  getUsers(): Promise<AdminUser[]>;
  getAllRequests(): Promise<AccessRequest[]>;
  decideRequest(id: string, approve: boolean, level?: AccessLevel): Promise<void>;
  setUserAccess(userId: string, grants: Grant[]): Promise<AdminUser>;
  setUserRole(userId: string, role: 'admin' | 'user'): Promise<AdminUser>;
  deleteUser(userId: string): Promise<void>;
  getMailSettings(): Promise<MailSettingsData>;
  /** The server checks the account (sign-in, no mail sent) before storing it. */
  saveMailSettings(settings: MailSettingsInput): Promise<MailSettingsData>;
  sendTestMail(to: string): Promise<MailSettingsData>;
  /** Pauses real sending for new mail for the given minutes; 0 resumes it. */
  holdMail(minutes: number): Promise<MailSettingsData>;
  /** Scenes and automations: everyone, within their own access. Running a scene returns each device's result. */
  runScene(id: string): Promise<SceneRunResult>;
  getAutomations(): Promise<AutomationsData>;
  saveScene(scene: SceneInput): Promise<AutomationsData>;
  deleteScene(id: string): Promise<AutomationsData>;
  saveAutomation(automation: AutomationInput): Promise<AutomationsData>;
  deleteAutomation(id: string): Promise<AutomationsData>;
  /** Runs the automation's actions now, whatever its trigger. */
  runAutomation(id: string): Promise<AutomationsData>;
  setAutomationLocation(latitude: number, longitude: number): Promise<AutomationsData>;
}

/** A personal API token as listed (the token itself is never stored, only shown once at creation). */
export interface ApiToken {
  id: string;
  name: string;
  /** The token's last 4 characters, to tell them apart. */
  hint: string;
  scope: 'read' | 'control' | 'ai';
  created_at: number;
  last_used_at: number | null;
  /** An AI token's end (seconds); null: it does not expire. */
  expires_at?: number | null;
  /** An AI token's narrowing, and how it was made ("oauth": the app signed in from the internet). */
  options?: { read_only?: boolean; camera?: boolean; via?: 'oauth' | 'chat'; app?: string };
}

/** The phone's way (remote access) for the user's own AI. */
export interface AiRemote {
  available: boolean;
  enabled: boolean;
  connected: boolean;
  mcp_url: string | null;
  admin: boolean;
}

export type AiChatMode = 'off' | 'fallback' | 'all';

/** The user's own AI in the chat (server/ai_chat.py). */
export interface AiChatSettings {
  configured: boolean;
  connected: boolean;
  connection_id: string | null;
  connection_name: string | null;
  provider: string | null;
  model: string | null;
  base_url: string | null;
  key_hint: string | null;
  mode: AiChatMode;
  read_only: boolean;
  camera: boolean;
  providers: Record<string, { label: string; key: boolean; local: boolean; models: string[]; base_url: string }>;
  /** GitHub Copilot's runtime on the central (downloaded when turned on). */
  /** unsupported (no runtime for the central's machine type), plugin_off (an admin has to turn the plugin on), installing (on its
   * way to the central), missing (there, unpacked at the first use), preparing, ready, failed. */
  copilot?: { state: 'unsupported' | 'plugin_off' | 'installing' | 'missing' | 'preparing' | 'ready' | 'failed'; error: string | null };
}

export interface AiChatInput {
  provider: string;
  model: string;
  /** Empty: keep the stored one. */
  api_key?: string;
  base_url?: string;
  mode?: AiChatMode;
  read_only?: boolean;
  camera?: boolean;
  name?: string;
}

/** What the AI did in a chat answer. */
export interface AiChatAction {
  kind: 'device' | 'scene' | 'automation';
  name: string;
  status: 'sent' | 'waiting' | 'denied' | 'failed';
  controller?: string | null;
  device_id?: string | null;
  what?: string;
  /** A simulated device (or one on a simulated controller): nothing real was switched. */
  simulated?: boolean;
}

export interface AiChatAnswer {
  conversation_id: string;
  text: string;
  provider: string;
  model: string;
  actions: AiChatAction[];
}

/** One step of an AI connection (the Claude app, the chat): sent, waiting, approved, refused. */
export interface AiActivityEvent {
  id: number;
  at: number;
  action: 'sent' | 'pending' | 'approved' | 'rejected' | 'denied';
  ok: boolean;
  device_name: string | null;
  target: string | null;
  device_id: string | null;
  details: { token?: string; scene?: string; automation?: string } & Record<string, unknown>;
}

/** An AI app asking to sign in (the consent page). */
export interface AiSignInRequest {
  app: string;
  /** A known AI app (Claude), or a program on this computer (`local`). */
  known: boolean;
  local: boolean;
  returns_to: string;
  expires_at: number;
  read_only: boolean;
  camera: boolean;
  /** The wizard's name for it, or null (the page proposes one). */
  name: string | null;
}

/** How long an AI token lasts, and its own narrowing. */
export interface AiTokenExtra {
  days?: number;
  options?: { read_only?: boolean; camera?: boolean };
}

export type AiLevel = 'allow' | 'confirm' | 'deny';
export type AiStopped = null | 'mine' | 'everyone';

/** One function of a device and what an AI may do with it (server/ai_policy.py). */
export interface AiFunction {
  capability: string;
  type: string;
  /** Whether it can be set or done at all (a reading has only a read level). */
  writable: boolean;
  label?: string | null;
  category: string;
  device_class?: string | null;
  read: AiLevel;
  write: AiLevel;
  off?: AiLevel | null;
  reason?: string | null;
  source: 'default' | 'driver' | 'plugged' | 'admin';
  /** The level without the admin's own word (the catalogue's, the driver's, by what is plugged in). */
  default_write: AiLevel;
  default_read: AiLevel;
  /** Whether an admin set this one itself. */
  own_write: boolean;
  own_read: boolean;
  /** A camera's picture: its own level (and the suggestion, and whether an admin set it). */
  picture?: AiLevel;
  default_picture?: AiLevel;
  own_picture?: boolean;
  plugged?: string | null;
  unset: boolean;
  general: boolean;
  safety: boolean;
}

export interface AiOptions {
  /** An AI may propose scenes and automations (each one approved by its user). */
  propose: boolean;
}

export interface AiPolicyOverview {
  options?: AiOptions;
  devices: { controller: string; controller_name?: string; device_id: string; name: string; protected: boolean;
    driver?: string | null; driver_name?: { en: string; hu: string } | null;
    channels: { index: number; name?: string | null; functions: AiFunction[] }[] }[];
  plugged: string[];
}

export interface AiPolicyInput {
  target: string;
  device_id: string;
  channel: number;
  /** "<type>#<instance>"; null: what is plugged into the whole output. */
  capability: string | null;
  write?: AiLevel | 'default';
  read?: AiLevel | 'default';
  plugged?: string;
  allow_safety?: boolean;
}

/** What the user's AI asked, waiting for the user's approval: the central's own record of it. */
export interface AiApproval {
  id: string;
  /** command, scene, automation: run now; scene_save, automation_save, scene_delete, automation_delete: a scene or
   * automation the AI proposes (new, changed or deleted), saved only when the user approves it. */
  kind: 'command' | 'scene' | 'automation' | 'scene_save' | 'automation_save' | 'scene_delete' | 'automation_delete';
  token_name?: string | null;
  target?: string | null;
  device_id?: string | null;
  summary: { device?: string; channel?: number; channel_name?: string | null; capability?: string | null;
    set?: Record<string, unknown>; action?: string; args?: Record<string, unknown>; scene?: string; automation?: string;
    /** A proposal: new, edit or delete; the item's id (edit, delete) and the proposed scene or automation (checked). */
    change?: 'new' | 'edit' | 'delete'; id?: string | null;
    draft?: { name: string; enabled?: boolean; trigger?: AutomationTrigger; actions: AutomationAction[]; loop_limit?: number } | null };
  status: string;
  created_at: number;
  expires_at: number;
}

export type PluginSettingValue = string | number | boolean;

export interface PluginSettingSpec {
  type: 'string' | 'boolean' | 'integer' | 'number' | 'enum';
  default?: PluginSettingValue;
  label?: string;
  label_hu?: string;
  values?: string[];
  /** An enum's values in words (English; Hungarian below). */
  titles?: Record<string, string>;
  titles_hu?: Record<string, string>;
  min?: number;
  max?: number;
}


export interface PluginOnController {
  controller: string;
  name: string;
  online?: boolean;
  central: boolean;
  /** installed; on its way (waiting, downloading, installing); failed; removing; not_here (not needed there);
   * not_possible (see reasons); too_old (the controller's version knows no plugins); offline (told nothing yet). */
  state: 'installed' | 'waiting' | 'downloading' | 'installing' | 'failed' | 'removing' | 'not_here' | 'not_possible' | 'too_old' | 'offline';
  progress?: number | null;
  error?: string | null;
  reasons: PluginReason[];
}

export interface PluginInfo {
  id: string;
  name: string;
  name_hu: string;
  description: string;
  description_hu: string;
  kind: string[];
  /** What it adds (e.g. {"tts": "piper"}). */
  provides?: Record<string, string | string[]>;
  criticality: 'essential' | 'optional';
  runs_on: 'central' | 'where_needed' | 'every_controller';
  stage: 'stable' | 'experimental' | 'deprecated';
  access: string[];
  conflicts: string[];
  size: { download_mb?: number; installed_mb?: number };
  licence: { name: string | null; accept: boolean; accepted: boolean; has_text: boolean };
  enabled: boolean;
  /** Every plugin it needs (directly or through others). */
  needs: string[];
  /** Turned-on plugins that need it. */
  needed_by: string[];
  settings_schema: Record<string, PluginSettingSpec>;
  settings: Record<string, PluginSettingValue>;
  controllers: PluginOnController[];
}


export interface SatelliteInput {
  name: string;
  room: string;
  /** Whose rights it acts with. */
  user_id?: string;
  simulated?: boolean;
  host?: string;
  port?: number;
  /** Empty: a new device, which gets its own. */
  key?: string;
}

/** One spoken command ("Hé, Perec", on the central's microphone or a satellite) and its answer. */
export interface VoiceTurn {
  id: string;
  /** Unix seconds when it was heard; when it last changed (heard, then answered). */
  at: number;
  updated: number;
  heard: string;
  /** Still being answered (the answer comes in a later read). */
  pending?: boolean;
  answer?: string | null;
  by: 'assistant' | 'ai';
  /** The voice satellite it was said to; none: the central's own microphone. */
  satellite?: { name: string; room: string };
  provider?: string | null;
  actions?: AiChatAction[];
  answer_detail?: AssistAnswer;
  /** The conversation it went on (the chat goes on with it). */
  conversation?: string | null;
  ai_conversation?: string | null;
}
