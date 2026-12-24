/**
 * The visual models.json editor: the model, its channels with their capabilities, the selected capability's fields
 * (the Inspector, from the schema) and the palette of the catalogue. Every change is written to the same text the
 * JSON view shows (two-way: a change typed there shows here at once).
 */
import {
  Alert, Box, Button, Chip, IconButton, InputAdornment, MenuItem, Paper, Stack, Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import Add from '@mui/icons-material/Add';
import ContentCopy from '@mui/icons-material/ContentCopy';
import DeleteOutline from '@mui/icons-material/DeleteOutline';
import DragIndicator from '@mui/icons-material/DragIndicator';
import Search from '@mui/icons-material/Search';
import { useEffect, useMemo, useState, type DragEvent } from 'react';
import { capabilityMessages, useI18n, useMessages } from '@george-home/shared-ui';
import { devtoolMessages } from '../messages';
import type { CapabilityWords } from './schemaTexts';
import {
  capabilityLabel, fieldsOf, layoutOf, nextChannel, paletteItems, stringify, templateUsers, withCapability, withLayout, withModel,
  type Capability, type Channel, type Field, type ModelsDoc, type PaletteItem, type Selection,
} from './modelsDoc';

const DRAG_TYPE = 'application/x-george-capability';

// ---------------------------------------------------------------------------------------------------------------
// The palette (left column)

export function Palette({ onAdd, target }: { onAdd: (body: Capability) => void; target: string | null }) {
  const t = useMessages(devtoolMessages);
  const [query, setQuery] = useState('');
  const ct = useMessages(capabilityMessages);
  const items = useMemo(() => paletteItems(ct), [ct]);
  const words = query.trim().toLowerCase();
  const shown = words ? items.filter(item => item.type.includes(words) || item.label.toLowerCase().includes(words)) : items;
  const group = (id: PaletteItem['group']) => shown.filter(item => item.group === id);
  const groups: [PaletteItem['group'], string][] = [['features', t('paletteFeatures')], ['sensors', t('paletteSensors')], ['generic', t('paletteGeneric')]];
  return (
    <Box sx={{ borderTop: 1, borderColor: 'divider', display: 'flex', flexDirection: 'column', minHeight: 0, flex: 1.3 }}>
      <Typography variant="overline" color="text.secondary" sx={{ px: 2, pt: 1 }}>{t('palette')}</Typography>
      <Box sx={{ px: 1.5, pb: 1 }}>
        <TextField size="small" fullWidth placeholder={t('paletteSearch')} value={query} onChange={event => setQuery(event.target.value)}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><Search fontSize="small" /></InputAdornment> } }} />
        <Typography variant="caption" color="text.secondary" display="block" mt={0.5}>
          {target ? t('paletteTarget', { channel: target }) : t('paletteNoTarget')}
        </Typography>
      </Box>
      <Box sx={{ overflow: 'auto', px: 1.5, pb: 2, minHeight: 0 }}>
        {groups.map(([id, title]) => group(id).length > 0 && (
          <Box key={id} mb={1.5}>
            <Typography variant="caption" fontWeight={650} display="block" mb={0.5}>{title}</Typography>
            <Stack gap={0.5}>
              {group(id).map(item => (
                <Paper key={item.type} variant="outlined" draggable
                  onDragStart={event => { event.dataTransfer.setData(DRAG_TYPE, JSON.stringify(item.body)); event.dataTransfer.effectAllowed = 'copy'; }}
                  sx={{ display: 'flex', alignItems: 'center', gap: 0.5, pl: 0.5, pr: 0.25, py: 0.25, cursor: 'grab', bgcolor: 'action.hover' }}>
                  <DragIndicator fontSize="small" sx={{ color: 'text.disabled' }} />
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography variant="body2" noWrap>{item.label}</Typography>
                    <Typography variant="caption" color="text.secondary" noWrap display="block" sx={{ fontFamily: 'monospace', lineHeight: 1.2 }}>{item.type}</Typography>
                  </Box>
                  <Tooltip title={t('paletteAdd')}>
                    <span><IconButton size="small" disabled={!target} aria-label={`${t('paletteAdd')}: ${item.type}`} onClick={() => onAdd(item.body)}><Add fontSize="small" /></IconButton></span>
                  </Tooltip>
                </Paper>
              ))}
            </Stack>
          </Box>
        ))}
        {!shown.length && <Typography variant="body2" color="text.secondary">{t('paletteNone')}</Typography>}
      </Box>
    </Box>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// The Inspector

/** A list typed as "a, b, c": its own text while typing, the list in the file. */
function ListField({ field, value, onChange }: { field: Field; value: unknown; onChange: (value: string[] | undefined) => void }) {
  const joined = Array.isArray(value) ? value.join(', ') : '';
  const [text, setText] = useState(joined);
  useEffect(() => { setText(current => (current.split(',').map(part => part.trim()).filter(Boolean).join(', ') === joined ? current : joined)); }, [joined]);
  return (
    <TextField size="small" label={field.key} helperText={field.description} value={text} fullWidth
      onChange={event => {
        setText(event.target.value);
        const items = event.target.value.split(',').map(part => part.trim()).filter(Boolean);
        onChange(items.length ? items : undefined);
      }} />
  );
}

function FieldEditor({ field, value, onChange }: { field: Field; value: unknown; onChange: (value: unknown) => void }) {
  const t = useMessages(devtoolMessages);
  if (field.kind === 'select') {
    return (
      <TextField select size="small" label={field.key} helperText={field.description} value={value ?? ''} fullWidth
        onChange={event => onChange(event.target.value === '' ? undefined : event.target.value)}>
        {!field.required && <MenuItem value=""><em>{t('fieldUnset')}</em></MenuItem>}
        {field.options!.map(option => <MenuItem key={option} value={option}>{option}</MenuItem>)}
      </TextField>
    );
  }
  if (field.kind === 'multi') {
    const chosen = Array.isArray(value) ? value as string[] : [];
    return (
      <Box>
        <Typography variant="caption" color="text.secondary">{field.key}</Typography>
        <Stack direction="row" gap={0.5} flexWrap="wrap" useFlexGap my={0.5}>
          {field.options!.map(option => {
            const on = chosen.includes(option);
            return <Chip key={option} size="small" label={option} color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'}
              onClick={() => {
                const next = on ? chosen.filter(item => item !== option) : field.options!.filter(item => item === option || chosen.includes(item));
                onChange(next.length ? next : undefined);
              }} />;
          })}
        </Stack>
        {field.description && <Typography variant="caption" color="text.secondary" display="block">{field.description}</Typography>}
      </Box>
    );
  }
  if (field.kind === 'list') return <ListField field={field} value={value} onChange={onChange} />;
  if (field.kind === 'switch') {
    return (
      <Stack direction="row" alignItems="center" gap={1}>
        <Switch size="small" checked={value === true} onChange={event => onChange(event.target.checked ? true : undefined)} />
        <Box>
          <Typography variant="body2" sx={{ fontFamily: 'monospace' }}>{field.key}</Typography>
          {field.description && <Typography variant="caption" color="text.secondary">{field.description}</Typography>}
        </Box>
      </Stack>
    );
  }
  const numeric = field.kind === 'number' || field.kind === 'integer';
  return (
    <TextField size="small" label={field.key} helperText={field.description} fullWidth required={field.required}
      type={numeric ? 'number' : 'text'} value={value ?? ''} slotProps={numeric ? { htmlInput: { step: field.kind === 'integer' ? 1 : 'any' } } : undefined}
      onChange={event => {
        const raw = event.target.value;
        if (raw === '') return onChange(undefined);
        onChange(numeric ? Number(raw) : raw);
      }} />
  );
}

function Inspector({ capability, onChange, onRemove }: {
  capability: Capability | null; onChange: (next: Capability) => void; onRemove: () => void;
}) {
  const t = useMessages(devtoolMessages);
  const ct = useMessages(capabilityMessages);
  const { language } = useI18n();
  if (!capability) {
    return <Typography variant="body2" color="text.secondary">{t('inspectorNone')}</Typography>;
  }
  const fields = fieldsOf(capability.type, language);
  const set = (key: string, value: unknown) => {
    const next: Capability = { ...capability };
    if (value === undefined) delete next[key];
    else next[key] = value;
    onChange(next);
  };
  return (
    <Stack gap={1.75}>
      <Stack direction="row" alignItems="flex-start" gap={1}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography fontWeight={650}>{capabilityLabel(ct, capability.type)}</Typography>
          <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{capability.type}</Typography>
        </Box>
        <Tooltip title={t('removeCapability')}><IconButton size="small" aria-label={t('removeCapability')} onClick={onRemove}><DeleteOutline fontSize="small" /></IconButton></Tooltip>
      </Stack>
      {fields.length === 0 && <Alert severity="warning">{t('inspectorUnknown')}</Alert>}
      {fields.map(field => <FieldEditor key={field.key} field={field} value={capability[field.key]} onChange={value => set(field.key, value)} />)}
    </Stack>
  );
}

// ---------------------------------------------------------------------------------------------------------------
// The form

function capabilityLine(words: CapabilityWords, capability: Capability) {
  const extra = [capability.label, capability.device_class, capability.unit].filter(item => typeof item === 'string' && item);
  return { name: `${capabilityLabel(words, capability.type)}${(capability.instance ?? 1) > 1 ? ` #${capability.instance}` : ''}`, extra: extra.join(' · ') };
}

export function ModelsForm({ doc, text, selection, onSelect, onText, onShowJson }: {
  doc: ModelsDoc; text: string; selection: Selection; onSelect: (selection: Selection) => void;
  onText: (text: string) => void; onShowJson: () => void;
}) {
  const t = useMessages(devtoolMessages);
  const ct = useMessages(capabilityMessages);
  const [over, setOver] = useState<number | null>(null);
  const model = Math.min(selection.model, doc.models.length - 1);
  const { channels, template } = layoutOf(doc, model);
  const entry = doc.models[model];
  const write = (next: ModelsDoc) => onText(stringify(next, text));
  const writeChannels = (next: Channel[]) => write(withLayout(doc, model, next));
  const selected = selection.item !== null ? channels[selection.channel]?.capabilities[selection.item] ?? null : null;

  const drop = (index: number) => (event: DragEvent) => {
    event.preventDefault();
    setOver(null);
    const raw = event.dataTransfer.getData(DRAG_TYPE);
    if (!raw) return;
    const added = withCapability(channels, index, JSON.parse(raw) as Capability);
    writeChannels(added.channels);
    onSelect({ model, channel: index, item: added.item });
  };
  const changeCapability = (next: Capability) => {
    const copy = structuredClone(channels);
    copy[selection.channel].capabilities[selection.item!] = next;
    writeChannels(copy);
  };
  const removeCapability = (channel: number, item: number) => {
    const copy = structuredClone(channels);
    copy[channel].capabilities.splice(item, 1);
    writeChannels(copy);
    onSelect({ model, channel, item: null });
  };
  const addChannel = () => {
    const next = [...structuredClone(channels), { channel: nextChannel(channels), capabilities: [] }];
    writeChannels(next);
    onSelect({ model, channel: next.length - 1, item: null });
  };
  /** Another channel like this one (the next outlet of a strip): its capabilities, the next number, no label. */
  const copyChannel = (index: number) => {
    const { label: _, ...copy } = structuredClone(channels[index]);
    const next = [...structuredClone(channels), { ...copy, channel: nextChannel(channels) }];
    writeChannels(next);
    onSelect({ model, channel: next.length - 1, item: null });
  };
  const removeChannel = (index: number) => {
    writeChannels(channels.filter((_, at) => at !== index));
    onSelect({ model, channel: Math.max(0, index - 1), item: null });
  };
  const setChannel = (index: number, change: (channel: Channel) => void) => {
    const copy = structuredClone(channels);
    change(copy[index]);
    writeChannels(copy);
  };

  return (
    <Box sx={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 300px' }}>
      <Box sx={{ overflow: 'auto', p: 2, minHeight: 0 }}>
        {doc.models.length > 1 && (
          <TextField select size="small" label={t('modelPick')} value={model} sx={{ mb: 2, minWidth: 260 }}
            onChange={event => onSelect({ model: Number(event.target.value), channel: 0, item: null })}>
            {doc.models.map((item, index) => <MenuItem key={index} value={index}>{item.name}</MenuItem>)}
          </TextField>
        )}
        <Stack direction="row" gap={1.5} mb={2} flexWrap="wrap" useFlexGap>
          <TextField size="small" label={t('modelName')} value={entry.name} required sx={{ flex: 1, minWidth: 200 }} helperText={t('modelNameHint')}
            onChange={event => write(withModel(doc, model, item => { item.name = event.target.value; }))} />
          {Object.entries(entry.match ?? {}).map(([key, value]) => (
            <TextField key={key} size="small" label={`match.${key}`} value={typeof value === 'string' ? value : JSON.stringify(value)} sx={{ flex: 1, minWidth: 200 }}
              helperText={t('matchHint')}
              onChange={event => write(withModel(doc, model, item => { item.match = { ...item.match, [key]: event.target.value }; }))} />
          ))}
        </Stack>
        {template && <Alert severity="info" sx={{ mb: 2 }}>{t('templateNote', { name: template, count: templateUsers(doc, template) })}</Alert>}

        <Stack gap={1.5}>
          {channels.map((channel, index) => (
            <Paper key={index} variant="outlined" onClick={() => selection.channel !== index && onSelect({ model, channel: index, item: null })}
              onDragOver={event => { if (event.dataTransfer.types.includes(DRAG_TYPE)) { event.preventDefault(); setOver(index); } }}
              onDragLeave={() => setOver(current => (current === index ? null : current))} onDrop={drop(index)}
              sx={{ p: 1.5, borderColor: selection.channel === index ? 'primary.main' : 'divider', borderWidth: selection.channel === index ? 2 : 1,
                bgcolor: over === index ? 'action.hover' : undefined }}>
              <Stack direction="row" alignItems="center" gap={1} mb={1}>
                <Typography fontWeight={650}>{t('channelTitle', { number: channel.channel })}</Typography>
                <TextField size="small" variant="standard" placeholder={t('channelLabel')} value={channel.label ?? ''} sx={{ flex: 1, maxWidth: 220 }}
                  onChange={event => setChannel(index, item => { if (event.target.value) item.label = event.target.value; else delete item.label; })} />
                <Box sx={{ flex: 1 }} />
                <Tooltip title={t('copyChannel')}><IconButton size="small" aria-label={`${t('copyChannel')}: ${channel.channel}`} onClick={event => { event.stopPropagation(); copyChannel(index); }}><ContentCopy fontSize="small" /></IconButton></Tooltip>
                {channels.length > 1 && (
                  <Tooltip title={t('removeChannel')}><IconButton size="small" aria-label={t('removeChannel')} onClick={event => { event.stopPropagation(); removeChannel(index); }}><DeleteOutline fontSize="small" /></IconButton></Tooltip>
                )}
              </Stack>
              <Stack gap={0.75}>
                {channel.capabilities.map((capability, item) => {
                  const line = capabilityLine(ct, capability);
                  const active = selection.channel === index && selection.item === item;
                  return (
                    <Paper key={item} variant="outlined" role="button" aria-pressed={active}
                      onClick={event => { event.stopPropagation(); onSelect({ model, channel: index, item }); }}
                      sx={{ px: 1.5, py: 0.75, cursor: 'pointer', display: 'flex', alignItems: 'baseline', gap: 1,
                        borderColor: active ? 'primary.main' : 'divider', borderWidth: active ? 2 : 1, bgcolor: active ? 'action.selected' : undefined }}>
                      <Typography variant="body2" fontWeight={active ? 650 : 400}>{line.name}</Typography>
                      <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>{capability.type}</Typography>
                      <Box sx={{ flex: 1 }} />
                      <Typography variant="caption" color="text.secondary">{line.extra}</Typography>
                    </Paper>
                  );
                })}
                <Box sx={{ border: 1, borderStyle: 'dashed', borderColor: over === index ? 'primary.main' : 'divider', borderRadius: 1, py: 0.75, textAlign: 'center' }}>
                  <Typography variant="caption" color="text.secondary">{channel.capabilities.length ? t('dropHere') : t('dropFirst')}</Typography>
                </Box>
              </Stack>
            </Paper>
          ))}
        </Stack>
        <Stack direction="row" gap={1} mt={1.5}>
          <Button size="small" startIcon={<Add />} onClick={addChannel}>{t('addChannel')}</Button>
          <Box sx={{ flex: 1 }} />
          <Button size="small" onClick={onShowJson}>{t('showJson')}</Button>
        </Stack>
      </Box>
      <Box sx={{ borderLeft: 1, borderColor: 'divider', overflow: 'auto', p: 2, minHeight: 0 }}>
        <Typography variant="overline" color="text.secondary" display="block" mb={1}>{t('inspector')}</Typography>
        <Inspector capability={selected} onChange={changeCapability}
          onRemove={() => selection.item !== null && removeCapability(selection.channel, selection.item)} />
      </Box>
    </Box>
  );
}
