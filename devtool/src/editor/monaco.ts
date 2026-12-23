/**
 * Monaco (the editor of VSCode), loaded only when the integration editor opens: the documentation pages never pay
 * for it. Its workers come from our own origin (no CDN), like Pyodide. The description files are checked against
 * the same JSON Schemas VSCode uses for the repository (devtool/schemas, made by devtool/python/schemas.py), so a
 * wrong capability or value is underlined while typing and the catalogue's names are offered for completion.
 */
import * as monaco from 'monaco-editor';
import EditorWorker from 'monaco-editor/editor/editor.worker.js?worker';
import JsonWorker from 'monaco-editor/language/json/json.worker.js?worker';
import manifestSchema from '../../schemas/manifest.schema.json';
import modelsSchema from '../../schemas/models.schema.json';
import stringsSchema from '../../schemas/strings.schema.json';

(globalThis as unknown as { MonacoEnvironment: monaco.Environment }).MonacoEnvironment = {
  getWorker: (_id: string, label: string) => (label === 'json' ? new JsonWorker() : new EditorWorker()),
};

monaco.json.jsonDefaults.setDiagnosticsOptions({
  validate: true,
  allowComments: false,
  enableSchemaRequest: false,
  // A broken rule of the schema is an error: the controller refuses the file just the same.
  schemaValidation: 'error',
  schemas: [
    { uri: 'https://george-home.local/schemas/manifest.schema.json', fileMatch: ['**/manifest.json'], schema: manifestSchema },
    { uri: 'https://george-home.local/schemas/models.schema.json', fileMatch: ['**/models.json'], schema: modelsSchema },
    { uri: 'https://george-home.local/schemas/strings.schema.json', fileMatch: ['**/strings.hu.json'], schema: stringsSchema },
  ],
});

export { monaco };

/** The language of a driver file, by its name. */
export function languageOf(path: string) {
  if (path.endsWith('.py')) return 'python';
  if (path.endsWith('.json')) return 'json';
  if (path.endsWith('.md')) return 'markdown';
  return 'plaintext';
}

/** The model's address: drivers/<id>/<path>, the way the schemas' fileMatch and the error messages name it. */
export const uriOf = (driverId: string, path: string) => monaco.Uri.parse(`file:///drivers/${driverId}/${path}`);
