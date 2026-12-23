/**
 * Python in the browser (Pyodide): the drivers' common core (drivers/_core) and the tool's own modules
 * (devtool/python), loaded once at start. Python checks the description files, makes the driver skeleton and runs
 * it on its mock, with the code the controllers run. The load time is measured: the five-minute goal depends on it.
 */
import { loadPyodide, type PyodideAPI } from 'pyodide';
import { useEffect, useState } from 'react';

// Only the modules the driver layer needs (pure Python, no third-party package).
const CORE = import.meta.glob<string>(
  ['../../drivers/__init__.py', '../../drivers/_core/{__init__,address,driver,errors,mock,model,quirks,catalog,schema,protobuf,mdns,camera,frames,modbus,ble_proxy,sockets}.py',
    '../../drivers/_core/catalog.json'],
  { query: '?raw', import: 'default', eager: true });
const OWN = import.meta.glob<string>('../python/{simulator,skeleton,package,check}.py', { query: '?raw', import: 'default', eager: true });

export type Files = Record<string, string>;
export interface ReportedDevice {
  id: string;
  driver: string;
  model?: string;
  online?: boolean;
  problem?: string;
  channels: { index: number; name?: string; label?: string; capabilities: Record<string, unknown>[] }[];
}
export type CommandAnswer =
  | { ok: true; device: ReportedDevice; messages: unknown[] }
  | { ok: false; error: string; detail: string; messages: unknown[] };

export interface PythonRuntime {
  validate: (manifest: unknown, models: unknown) => string | null;
  /** extra: the Hungarian names of choice values; the simulated device's channel count when the device tells it. */
  makeFolder: (manifest: unknown, models: unknown, kindLabel: string,
    extra?: { value_names?: Record<string, string>; example_channels?: number }) => Files;
  /** keepState: the simulated device keeps its state (a file was saved while trying it). */
  /** model: a models.json model's name to simulate (the mock's own device without it). */
  start: (driverId: string, files: Files, keepState?: boolean, model?: string) => { device: ReportedDevice };
  command: (channel: number, capability: string, instance: number, command: Record<string, unknown>) => CommandAnswer;
  /** A camera driver's picture now, and the pictures it kept at the simulated camera's events. */
  snapshot: () => Blob;
  eventPictures: () => { id: string; at: number; event: string }[];
  eventPicture: (id: string) => Blob;
  zip: (driverId: string, files: Files) => Blob;
  /** The Check button: the repository's rules on the folder (devtool/python/check.py). */
  check: (driverId: string, files: Files) => CheckResult[];
  /** A driver folder from a zip: drivers/<id>/..., <id>/... or the root (the folder is where manifest.json is). */
  unzip: (data: ArrayBuffer) => Opened;
  /** Seconds from the start of the load until Python was ready. */
  seconds: number;
  version: string;
}

export interface CheckResult { id: 'files' | 'strings' | 'imports' | 'mock' | 'link'; ok: boolean; problems: string[]; skipped?: boolean }

export type Opened = { id: string; files: Files } | { error: 'not_zip' | 'no_manifest' | 'no_id' | 'not_text'; file?: string };

function base64(data: ArrayBuffer) {
  const bytes = new Uint8Array(data);
  let text = '';
  for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(text);
}

/** A picture the driver gave ({"type", "data": base64}) as a Blob; the driver's refusal as an Error. */
function picture(answer: { type?: string; data?: string; error?: string }): Blob {
  if (!answer.data) throw new Error(answer.error ?? 'no picture');
  return new Blob([Uint8Array.from(atob(answer.data), char => char.charCodeAt(0))], { type: answer.type });
}

async function start(): Promise<PythonRuntime> {
  const began = performance.now();
  const pyodide: PyodideAPI = await loadPyodide({ indexURL: new URL('pyodide/', document.baseURI).href });
  const home = '/home/pyodide';
  const write = (target: string, source: string) => {
    pyodide.FS.mkdirTree(target.slice(0, target.lastIndexOf('/')));
    pyodide.FS.writeFile(target, source);
  };
  for (const [path, source] of Object.entries(CORE)) write(`${home}/${path.replace('../../', '')}`, source);
  for (const [path, source] of Object.entries(OWN)) write(`${home}/${path.replace('../python/', '')}`, source);
  const py = pyodide.pyimport('simulator');
  const checker = pyodide.pyimport('check');
  const version = String(pyodide.runPython('import sys; sys.version.split()[0]'));
  const json = (value: unknown) => JSON.stringify(value);
  return {
    validate: (manifest, models) => py.validate(json(manifest), json(models)) ?? null,
    makeFolder: (manifest, models, kindLabel, extra) =>
      JSON.parse(py.make_folder(json(manifest), json(models), kindLabel, extra ? json(extra) : null)),
    start: (driverId, files, keepState = false, model) => JSON.parse(py.start(driverId, json(files), null, keepState, model ?? null)),
    command: (channel, capability, instance, command) => JSON.parse(py.command(channel, capability, instance, json(command))),
    snapshot: () => picture(JSON.parse(py.snapshot())),
    eventPictures: () => JSON.parse(py.event_pictures()),
    eventPicture: id => picture(JSON.parse(py.event_picture(id))),
    zip: (driverId, files) => {
      const bytes = Uint8Array.from(atob(py.zip_folder(driverId, json(files))), char => char.charCodeAt(0));
      return new Blob([bytes], { type: 'application/zip' });
    },
    unzip: data => JSON.parse(py.unzip_folder(base64(data))),
    check: (driverId, files) => JSON.parse(checker.check(driverId, json(files))),
    seconds: (performance.now() - began) / 1000,
    version,
  };
}

let loading: Promise<PythonRuntime> | null = null;

/** Starts the load (once); later calls share it. */
export function loadPython() {
  loading ??= start();
  return loading;
}

export type PythonState = { status: 'loading' } | { status: 'ready'; runtime: PythonRuntime } | { status: 'failed'; error: string };

export function usePython(): PythonState {
  const [state, setState] = useState<PythonState>({ status: 'loading' });
  useEffect(() => {
    let live = true;
    loadPython().then(runtime => live && setState({ status: 'ready', runtime }),
      error => live && setState({ status: 'failed', error: String(error) }));
    return () => { live = false; };
  }, []);
  return state;
}
