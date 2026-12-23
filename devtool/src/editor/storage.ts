/**
 * The work in the browser: every integration open in the editor is kept in this browser's storage (its files and
 * the unsaved changes too), so a closed tab or a reload loses nothing. It stays on this computer only; the zip is
 * what goes anywhere else. Storage may be unavailable (a private window, blocked site data): then nothing is kept,
 * and the editor works the same.
 */
import type { Files } from '../python';

const KEY = 'george-home:devtool:projects';
const KEEP = 8;

export interface SavedProject { id: string; name: string; files: Files; buffers: Files; savedAt: number }

function readAll(): Record<string, SavedProject> {
  try {
    const value = JSON.parse(window.localStorage.getItem(KEY) ?? '{}');
    return value && typeof value === 'object' ? value as Record<string, SavedProject> : {};
  } catch {
    return {};
  }
}

function writeAll(projects: Record<string, SavedProject>) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(projects));
    return true;
  } catch {
    return false;
  }
}

/** The kept integrations, the newest first. */
export function savedProjects(): SavedProject[] {
  return Object.values(readAll()).filter(item => item && item.id && item.files).sort((a, b) => b.savedAt - a.savedAt);
}

/** Keeps one integration (the newest KEEP stay); false when the browser does not let it. */
export function keepProject(project: Omit<SavedProject, 'savedAt'>): boolean {
  const all = readAll();
  all[project.id] = { ...project, savedAt: Date.now() };
  const newest = Object.values(all).sort((a, b) => b.savedAt - a.savedAt).slice(0, KEEP);
  return writeAll(Object.fromEntries(newest.map(item => [item.id, item])));
}

export function forgetProject(id: string) {
  const all = readAll();
  delete all[id];
  writeAll(all);
}
