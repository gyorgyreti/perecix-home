/**
 * The middle of the integration editor: Monaco with one model per file of the driver's folder (its own undo
 * history and scroll position per file). JSON files are checked against the driver schemas while typing; the
 * Python error of the last reload is marked on its line. Ctrl+S / ⌘S saves. The problems Monaco finds are passed
 * up, so the folder and the Problems tab show them too.
 */
import { Box, CircularProgress, Stack, Typography, useColorScheme } from '@mui/material';
import { useEffect, useRef, useState } from 'react';
import { useMessages } from '@george-home/shared-ui';
import { devtoolMessages } from '../messages';
import type { PythonFailure } from '../Playground';
import type { Files } from '../python';

type MonacoModule = typeof import('./monaco');
type Editor = import('monaco-editor').editor.IStandaloneCodeEditor;
type ViewState = import('monaco-editor').editor.ICodeEditorViewState;

/** A problem Monaco found in a file (the JSON Schema check), 1-based line. */
export interface EditorProblem { line: number; column: number; message: string }

/** Where to jump: a new `nonce` jumps again to the same place. */
export interface Reveal { path: string; line: number; column?: number; nonce: number }

export function CodeEditor({ driverId, files, buffers, active, readOnly, failure, reveal, onEdit, onSave, onProblems }: {
  driverId: string; files: Files; buffers: Files; active: string | null; readOnly: boolean;
  failure: PythonFailure | null; reveal: Reveal | null;
  onEdit: (path: string, text: string) => void; onSave: () => void;
  onProblems: (problems: Record<string, EditorProblem[]>) => void;
}) {
  const t = useMessages(devtoolMessages);
  const host = useRef<HTMLDivElement>(null);
  const [api, setApi] = useState<MonacoModule | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const editor = useRef<Editor | null>(null);
  const views = useRef(new Map<string, ViewState | null>());
  const shown = useRef<string | null>(null);
  // A text set from outside (a save, a reopened file) is not an edit of the contributor's.
  const applying = useRef(false);
  const latest = useRef({ onEdit, onSave, onProblems });
  latest.current = { onEdit, onSave, onProblems };
  const { mode, systemMode } = useColorScheme();
  const dark = (mode === 'system' ? systemMode : mode) === 'dark';
  const prefix = `/drivers/${driverId}/`;

  useEffect(() => {
    let live = true;
    import('./monaco').then(module => live && setApi(module), error => live && setLoadError(String(error)));
    return () => { live = false; };
  }, []);

  // The editor itself, once Monaco is there; the folder's models go with it.
  useEffect(() => {
    if (!api || !host.current) return;
    const { monaco } = api;
    const created = monaco.editor.create(host.current, {
      model: null, automaticLayout: true, minimap: { enabled: false }, fontSize: 13, tabSize: 4, insertSpaces: true,
      scrollBeyondLastLine: false, renderWhitespace: 'selection', fixedOverflowWidgets: true,
    });
    created.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => latest.current.onSave());
    const edits = created.onDidChangeModelContent(() => {
      const model = created.getModel();
      if (!model || applying.current || !model.uri.path.startsWith(prefix)) return;
      latest.current.onEdit(model.uri.path.slice(prefix.length), model.getValue());
    });
    const markers = monaco.editor.onDidChangeMarkers(() => {
      const found: Record<string, EditorProblem[]> = {};
      for (const marker of monaco.editor.getModelMarkers({})) {
        if (marker.owner === 'python' || marker.severity < monaco.MarkerSeverity.Error || !marker.resource.path.startsWith(prefix)) continue;
        (found[marker.resource.path.slice(prefix.length)] ??= []).push({ line: marker.startLineNumber, column: marker.startColumn, message: marker.message });
      }
      latest.current.onProblems(found);
    });
    editor.current = created;
    return () => {
      edits.dispose();
      markers.dispose();
      created.dispose();
      editor.current = null;
      for (const model of monaco.editor.getModels()) if (model.uri.path.startsWith(prefix)) model.dispose();
    };
  }, [api, prefix]);

  // One model per file, holding the unsaved text when there is one.
  useEffect(() => {
    if (!api) return;
    const { monaco } = api;
    const paths = new Set(Object.keys(files));
    for (const model of monaco.editor.getModels()) {
      if (model.uri.path.startsWith(prefix) && !paths.has(model.uri.path.slice(prefix.length))) model.dispose();
    }
    for (const path of paths) {
      const text = buffers[path] ?? files[path];
      const uri = api.uriOf(driverId, path);
      const model = monaco.editor.getModel(uri);
      if (!model) monaco.editor.createModel(text, api.languageOf(path), uri);
      else if (model.getValue() !== text) {
        applying.current = true;
        model.pushEditOperations([], [{ range: model.getFullModelRange(), text }], () => null);
        applying.current = false;
      }
    }
  }, [api, driverId, prefix, files, buffers]);

  // The open file (its scroll and cursor kept per file).
  useEffect(() => {
    if (!api || !editor.current) return;
    const current = editor.current;
    const previous = shown.current;
    if (previous) views.current.set(previous, current.saveViewState());
    const model = active ? api.monaco.editor.getModel(api.uriOf(driverId, active)) : null;
    current.setModel(model);
    shown.current = model ? active : null;
    if (model && active) {
      const view = views.current.get(active);
      if (view) current.restoreViewState(view);
      // A file opened from the folder or a tab is there to be typed in.
      if (shown.current !== previous) current.focus();
    }
  }, [api, driverId, active, files]);

  useEffect(() => { editor.current?.updateOptions({ readOnly }); }, [api, readOnly]);
  useEffect(() => { api?.monaco.editor.setTheme(dark ? 'vs-dark' : 'vs'); }, [api, dark]);

  // The Python error of the last reload, on its line.
  useEffect(() => {
    if (!api) return;
    const { monaco } = api;
    for (const model of monaco.editor.getModels()) {
      if (!model.uri.path.startsWith(prefix)) continue;
      const mine = failure?.file && failure.line && model.uri.path === `${prefix}${failure.file}`;
      monaco.editor.setModelMarkers(model, 'python', mine ? [{
        severity: monaco.MarkerSeverity.Error, message: failure!.summary, startLineNumber: failure!.line!, endLineNumber: failure!.line!,
        startColumn: 1, endColumn: model.getLineMaxColumn(Math.min(failure!.line!, model.getLineCount())),
      }] : []);
    }
  }, [api, prefix, failure, files]);

  // A jump from the Problems tab.
  useEffect(() => {
    if (!api || !editor.current || !reveal || reveal.path !== active) return;
    const position = { lineNumber: reveal.line, column: reveal.column ?? 1 };
    editor.current.revealLineInCenter(reveal.line);
    editor.current.setPosition(position);
    editor.current.focus();
  }, [api, reveal, active]);

  return (
    <Box sx={{ position: 'relative', flex: 1, minHeight: 0 }}>
      <Box ref={host} sx={{ position: 'absolute', inset: 0 }} data-testid="code-editor" />
      {!api && (
        <Stack direction="row" gap={1.5} alignItems="center" sx={{ position: 'absolute', inset: 0, p: 3, alignItems: 'flex-start' }}>
          {loadError ? <Typography color="error">{t('editorFailed', { error: loadError })}</Typography>
            : <><CircularProgress size={18} /><Typography color="text.secondary">{t('editorLoading')}</Typography></>}
        </Stack>
      )}
    </Box>
  );
}
