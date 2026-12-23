/** The user's Screens: the list in their order, a new one (name, type, background), rename, delete, edit, open. */
import ArrowBack from '@mui/icons-material/ArrowBack';
import Add from '@mui/icons-material/Add';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import EditOutlined from '@mui/icons-material/EditOutlined';
import Fullscreen from '@mui/icons-material/Fullscreen';
import {
  Alert, Box, Button, Card, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, MenuItem,
  Snackbar, Stack, TextField, Tooltip, Typography,
} from '@mui/material';
import { useEffect, useState, type FormEvent } from 'react';
import { ApiError, SCREEN_TYPE_IDS, useMessages, type Screen, type ScreenTypeId } from '@george-home/shared-ui';
import type { CentralApi } from '../data/api';
import { screensMessages } from '../screensMessages';
import { ScreenEditor } from './ScreenEditor';
import { ScreenView } from './ScreenView';
import { BackgroundPicker, backgroundOf, useScreens, useTypeText, type RenderTile, type ScreenDeviceOption } from './screenParts';

export const SCREENS_ROUTE = '#/screens';
export const screenEditHash = (id: string) => `#/screens/${encodeURIComponent(id)}/szerkesztes`;
export const screenViewHash = (id: string) => `#/screen/${encodeURIComponent(id)}`;

/** "#/screens", "#/screens/<id>/szerkesztes" or "#/screen/<id>" (the kiosk view, for a bookmark). */
export type ScreensRoute = { view: 'list' } | { view: 'edit'; id: string } | { view: 'show'; id: string };

export function readScreensRoute(hash: string): ScreensRoute | undefined {
  if (hash === SCREENS_ROUTE) return { view: 'list' };
  const edit = /^#\/screens\/([^/]+)\/szerkesztes$/.exec(hash);
  if (edit) return { view: 'edit', id: decodeURIComponent(edit[1]) };
  const show = /^#\/screen\/([^/]+)$/.exec(hash);
  if (show) return { view: 'show', id: decodeURIComponent(show[1]) };
  return undefined;
}

/** Opens a page of a Screen from the list, marked so that leaving it steps back to the list (no new history entry). */
export function openFromList(hash: string) {
  location.hash = hash;
  history.replaceState({ fromScreens: true }, '');
}

/** Leaves a Screen's page: back to the list it was opened from, or to the list anew (e.g. opened from a bookmark). */
export function backToList(fallback: () => void) {
  if (history.state?.fromScreens) history.back();
  else fallback();
}

/** Opens the kiosk view; the click also asks the browser for full screen (allowed only from a user's gesture). */
export function openFullScreen(id: string) {
  openFromList(screenViewHash(id));
  void document.documentElement.requestFullscreen?.().catch(() => undefined);
}

function NameDialog({ title, initial, onSave, onClose, children }: {
  title: string; initial: string; onSave: (name: string) => Promise<void>; onClose: () => void; children?: React.ReactNode;
}) {
  const t = useMessages(screensMessages);
  const [name, setName] = useState(initial);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await onSave(name);
    } catch (reason) {
      setError(reason instanceof ApiError || reason instanceof Error ? reason.message : String(reason));
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" component="form" onSubmit={submit}>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Stack gap={2.5} sx={{ pt: 1 }}>
          {error && <Alert severity="error">{error}</Alert>}
          <TextField autoFocus label={t('name')} value={name} onChange={event => setName(event.target.value)}
            slotProps={{ htmlInput: { maxLength: 60 } }} required />
          {children}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t('cancel')}</Button>
        <Button type="submit" variant="contained" disabled={busy || !name.trim()}>{t('save')}</Button>
      </DialogActions>
    </Dialog>
  );
}

/** Admins: how many live video tiles a Screen may have (every user's Screens). */
function LiveLimit({ api }: { api: CentralApi }) {
  const t = useMessages(screensMessages);
  const [limit, setLimit] = useState<number | null>(null);
  const [saved, setSaved] = useState('');
  useEffect(() => { void api.getScreenSettings?.().then(settings => setLimit(settings.live_limit)).catch(() => undefined); }, [api]);
  if (limit === null || !api.setScreenSettings) return null;
  return (
    <Card sx={{ p: 2 }} data-testid="screens-live-limit">
      <Stack direction={{ xs: 'column', sm: 'row' }} gap={2} alignItems={{ sm: 'center' }}>
        <Stack sx={{ flex: 1 }} gap={0.5}>
          <Typography fontWeight={600}>{t('liveLimit')}</Typography>
          <Typography variant="body2" color="text.secondary">{t('liveLimitHint')}</Typography>
        </Stack>
        <TextField select size="small" value={limit} sx={{ minWidth: 96 }} inputProps={{ 'aria-label': t('liveLimit') }}
          onChange={event => {
            const next = Number(event.target.value);
            void api.setScreenSettings!({ live_limit: next }).then(settings => {
              setLimit(settings.live_limit);
              setSaved(t('liveLimitSaved', { count: settings.live_limit }));
            });
          }}>
          {Array.from({ length: 16 }, (_, index) => index + 1).map(count => <MenuItem key={count} value={count}>{count}</MenuItem>)}
        </TextField>
      </Stack>
      <Snackbar open={!!saved} autoHideDuration={3000} onClose={() => setSaved('')} message={saved} />
    </Card>
  );
}

export function ScreensPage({ api, refreshKey, onBack, onNavigate, isAdmin }: {
  api: CentralApi; refreshKey?: string; onBack: () => void; onNavigate: (hash: string) => void; isAdmin?: boolean;
}) {
  const t = useMessages(screensMessages);
  const typeText = useTypeText();
  const { screens, error, reload } = useScreens(api, refreshKey);
  const [creating, setCreating] = useState(false);
  const [type, setType] = useState<ScreenTypeId>('tablet_landscape');
  const [background, setBackground] = useState('builtin:aurora');
  const [deleting, setDeleting] = useState<Screen>();
  const [failure, setFailure] = useState('');

  return (
    <Stack gap={3}>
      <Stack direction="row" alignItems="center" gap={1}>
        <IconButton aria-label={t('back')} onClick={onBack}><ArrowBack /></IconButton>
        <Typography variant="h5" component="h1" sx={{ flex: 1 }}>{t('title')}</Typography>
        <Button variant="contained" startIcon={<Add />} onClick={() => setCreating(true)}>{t('create')}</Button>
      </Stack>
      <Typography color="text.secondary">{t('intro')}</Typography>
      {isAdmin && <LiveLimit api={api} />}
      {(error || failure) && <Alert severity="error" onClose={() => setFailure('')}>{failure || error}</Alert>}
      {screens === null ? <Typography>{t('loading')}</Typography> : screens.length === 0 ? (
        <Card sx={{ p: 3 }}><Typography color="text.secondary">{t('empty')}</Typography></Card>
      ) : (
        <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(300px, 1fr))' } }}>
          {screens.map(screen => {
            const kind = typeText(screen.type);
            return (
              <Card key={screen.id} sx={{ display: 'flex', flexDirection: 'column' }}>
                <Box aria-hidden sx={{ height: 140, backgroundImage: backgroundOf(api, screen.background), backgroundSize: 'cover',
                  backgroundPosition: 'center' }} />
                <Stack gap={0.5} sx={{ p: 2, flex: 1 }}>
                  <Typography variant="h6" component="h2" noWrap title={screen.name}>{screen.name}</Typography>
                  <Typography variant="body2" color="text.secondary">
                    {kind.name} · {kind.hint} · {t('tiles', { count: screen.tiles.length })}
                  </Typography>
                </Stack>
                <Stack direction="row" alignItems="center" gap={0.5} sx={{ px: 1.5, pb: 1.5, flexWrap: 'wrap' }}>
                  <Button variant="contained" size="small" startIcon={<Fullscreen />} aria-label={t('openFull', { name: screen.name })}
                    onClick={() => openFullScreen(screen.id)}>{t('open')}</Button>
                  <Button size="small" startIcon={<EditOutlined />} onClick={() => onNavigate(screenEditHash(screen.id))}>{t('edit')}</Button>
                  <Box sx={{ flex: 1 }} />
                  <Tooltip title={t('delete')}><IconButton size="small" aria-label={`${t('delete')}: ${screen.name}`} onClick={() => setDeleting(screen)}><DeleteOutline fontSize="small" /></IconButton></Tooltip>
                </Stack>
              </Card>
            );
          })}
        </Box>
      )}
      {creating && (
        <NameDialog title={t('create')} initial="" onClose={() => setCreating(false)}
          onSave={async name => {
            const id = await api.createScreen!({ name, type, background });
            setCreating(false);
            onNavigate(screenEditHash(id));
          }}>
          <TextField select label={t('type')} value={type} onChange={event => setType(event.target.value as ScreenTypeId)}>
            {SCREEN_TYPE_IDS.map(id => {
              const kind = typeText(id);
              return <MenuItem key={id} value={id}>{kind.name} <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>{kind.hint}</Typography></MenuItem>;
            })}
          </TextField>
          <Box>
            <Typography variant="body2" color="text.secondary" mb={1}>{t('background')}</Typography>
            <BackgroundPicker api={api} value={background} onChange={setBackground} />
          </Box>
        </NameDialog>
      )}
      <Dialog open={!!deleting} onClose={() => setDeleting(undefined)}>
        <DialogTitle>{t('deleteTitle', { name: deleting?.name ?? '' })}</DialogTitle>
        <DialogContent><DialogContentText>{t('deleteText')}</DialogContentText></DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleting(undefined)}>{t('cancel')}</Button>
          <Button color="error" variant="contained" onClick={async () => {
            const target = deleting!;
            setDeleting(undefined);
            try { await api.deleteScreen?.(target.id); } catch { setFailure(t('saveFailed')); }
            await reload();
          }}>{t('delete')}</Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}

/** The editor of one Screen, loaded with the user's Screens (another user's is not found). */
export function ScreenEditorPage({ api, id, refreshKey, options, renderTile, onBack }: {
  api: CentralApi; id: string; refreshKey?: string; options: ScreenDeviceOption[]; renderTile: RenderTile; onBack: () => void;
}) {
  const t = useMessages(screensMessages);
  const { screens, reload } = useScreens(api, refreshKey);
  const screen = screens?.find(item => item.id === id);
  if (screens === null) return <Typography>{t('loading')}</Typography>;
  if (!screen) {
    return (
      <Stack gap={2} alignItems="flex-start">
        <Typography variant="h5" component="h1">{t('notFound')}</Typography>
        <Button variant="outlined" onClick={onBack}>{t('back')}</Button>
      </Stack>
    );
  }
  return <ScreenEditor api={api} screen={screen} options={options} renderTile={renderTile} onBack={onBack} onChanged={() => void reload()} />;
}

/** The kiosk view of one Screen (its link can be bookmarked). */
export function ScreenKioskPage({ api, id, refreshKey, renderTile, onExit }: {
  api: CentralApi; id: string; refreshKey?: string; renderTile: RenderTile; onExit: () => void;
}) {
  const { screens } = useScreens(api, refreshKey);
  return <ScreenView api={api} screen={screens === null ? undefined : screens.find(item => item.id === id) ?? null}
    renderTile={renderTile} onExit={onExit} />;
}
