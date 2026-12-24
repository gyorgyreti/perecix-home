/**
 * Live preview of the drivers in the repository (#/local, #/local/<id>), with the local dev server only
 * (npm run dev:devtool). The contributor edits the folder in their own editor; on save the dev server announces the
 * file ("george-home:driver"), the page reads the folder again and its Python reloads the driver, keeping the
 * simulated device's state. Works the same for a folder unpacked from the zip and for one checked out from a branch.
 */
import { Alert, Box, Card, CardActionArea, CircularProgress, Container, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { useMessages } from '@george-home/shared-ui';
import { devtoolMessages } from './messages';
import { DriverPlayground } from './Playground';
import { usePython, type Files } from './python';

interface Folder { id: string; folder: string; files: Files }
type Loaded<T> = { status: 'loading' } | { status: 'ready'; value: T } | { status: 'missing' } | { status: 'no-server' };

async function load<T>(path: string): Promise<Loaded<T>> {
  try {
    const response = await fetch(path);
    if (response.status === 404) return { status: 'missing' };
    if (!response.ok || !(response.headers.get('content-type') ?? '').includes('json')) return { status: 'no-server' };
    return { status: 'ready', value: await response.json() as T };
  } catch {
    return { status: 'no-server' };
  }
}

/** Calls back when the dev server says a file of this driver (or any, without an id) was saved. */
function useSaved(id: string | null, callback: (file: string) => void) {
  useEffect(() => {
    const hot = import.meta.hot;
    if (!hot) return;
    const listener = (data: { id: string; file: string }) => { if (!id || data.id === id) callback(data.file); };
    hot.on('george-home:driver', listener);
    return () => hot.off('george-home:driver', listener);
  }, [id, callback]);
}

function DriverList({ go }: { go: (target: string) => void }) {
  const t = useMessages(devtoolMessages);
  const [list, setList] = useState<Loaded<{ id: string; name: string }[]>>({ status: 'loading' });
  const [saves, setSaves] = useState(0);
  useEffect(() => { void load<{ id: string; name: string }[]>('/__drivers').then(setList); }, [saves]);
  useSaved(null, useStableCallback(() => setSaves(value => value + 1)));
  if (list.status === 'loading') return <CircularProgress size={24} />;
  if (list.status !== 'ready') return <Alert severity="info">{t('liveNoServer')}</Alert>;
  if (!list.value.length) return <Alert severity="info">{t('liveEmpty')}</Alert>;
  return (
    <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: 'repeat(auto-fill, minmax(240px, 1fr))' } }}>
      {list.value.map(item => (
        <Card key={item.id} variant="outlined">
          <CardActionArea onClick={() => go(`local/${item.id}`)} sx={{ p: 2 }}>
            <Typography fontWeight={650}>{item.name}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ fontFamily: 'monospace' }}>drivers/{item.id}/</Typography>
          </CardActionArea>
        </Card>
      ))}
    </Box>
  );
}

/** A callback that keeps its identity (the listener is not re-registered at every render). */
function useStableCallback<T extends (...args: never[]) => void>(callback: T): T {
  const [holder] = useState(() => ({ current: callback }));
  holder.current = callback;
  const [stable] = useState(() => ((...args: never[]) => holder.current(...args)) as T);
  return stable;
}

function LiveDriver({ id }: { id: string }) {
  const t = useMessages(devtoolMessages);
  const python = usePython();
  const [folder, setFolder] = useState<Loaded<Folder>>({ status: 'loading' });
  const [saved, setSaved] = useState<{ file: string; at: Date } | null>(null);
  useEffect(() => { void load<Folder>(`/__drivers/${encodeURIComponent(id)}`).then(setFolder); }, [id]);
  useSaved(id, useStableCallback((file: string) => {
    void load<Folder>(`/__drivers/${encodeURIComponent(id)}`).then(next => {
      setFolder(next);
      setSaved({ file, at: new Date() });
    });
  }));

  if (folder.status === 'loading' || python.status === 'loading') {
    return <Stack direction="row" gap={1.5} alignItems="center"><CircularProgress size={20} /><Typography>{t('pythonLoading')}</Typography></Stack>;
  }
  if (folder.status === 'no-server') return <Alert severity="info">{t('liveNoServer')}</Alert>;
  if (folder.status === 'missing') return <Alert severity="warning">{t('liveMissing', { id })}</Alert>;
  if (python.status === 'failed') return <Alert severity="error">{t('pythonFailed', { error: python.error })}</Alert>;
  const { files } = folder.value;
  let name = id;
  let kind = { hu: id, en: id };
  try {
    name = JSON.parse(files['models.json']).models[0].name ?? id;
  } catch { /* the playground names the broken file */ }
  try {
    const label = JSON.parse(files['strings.hu.json']).name;
    if (label) kind = { hu: label, en: JSON.parse(files['manifest.json']).name ?? id };
  } catch { /* optional */ }
  return (
    <Stack gap={2}>
      <Typography variant="body2" color="text.secondary">
        {t('liveWatching', { id })}{saved ? ` · ${t('liveReloaded', { time: saved.at.toLocaleTimeString(), file: saved.file })}` : ''}
      </Typography>
      <DriverPlayground python={python.runtime} driverId={id} files={files} name={name} kindLabel={kind} folder={folder.value.folder} keepState />
    </Stack>
  );
}

export function LivePage({ id, go }: { id: string | null; go: (target: string) => void }) {
  const t = useMessages(devtoolMessages);
  return (
    <Container maxWidth="lg" sx={{ py: { xs: 3, sm: 5 } }}>
      <Typography variant="h4" component="h1">{id ?? t('liveTitle')}</Typography>
      {id
        ? <Typography component="a" href="#/local" variant="body2" sx={{ display: 'inline-block', mt: 1, mb: 3, color: 'primary.main' }}>← {t('liveAll')}</Typography>
        : <Typography color="text.secondary" mt={1} mb={4}>{t('liveHint')}</Typography>}
      {id ? <LiveDriver key={id} id={id} /> : <DriverList go={go} />}
    </Container>
  );
}
