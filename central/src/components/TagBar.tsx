import { Button, Chip, Stack, Typography } from '@mui/material';
import LocalOfferOutlined from '@mui/icons-material/LocalOfferOutlined';
import { defineMessages, useMessages } from '@george-home/shared-ui';

const messages = defineMessages({
  hu: { label: 'Tagek', all: 'Mind', allOn: 'Mind be', allOff: 'Mind ki', count: '{n} eszköz' },
  en: { label: 'Tags', all: 'All', allOn: 'All on', allOff: 'All off', count: '{n} devices' },
});

/** The tags of the devices the user can see: picking one shows only its devices, and switches them all at once. */
export function TagBar({ tags, selected, count, onSelect, onSwitchAll }: {
  tags: string[]; selected: string | null; count: number; onSelect: (tag: string | null) => void;
  /** Absent when the user may control none of the tag's devices. */
  onSwitchAll?: (on: boolean) => void;
}) {
  const t = useMessages(messages);
  if (!tags.length) return null;
  return (
    <Stack direction="row" alignItems="center" gap={1} flexWrap="wrap" useFlexGap mb={2} component="nav" aria-label={t('label')}>
      <LocalOfferOutlined fontSize="small" color="action" />
      <Chip label={t('all')} color={selected === null ? 'primary' : 'default'} variant={selected === null ? 'filled' : 'outlined'}
        onClick={() => onSelect(null)} />
      {tags.map(tag => (
        <Chip key={tag} label={tag} color={selected === tag ? 'primary' : 'default'}
          variant={selected === tag ? 'filled' : 'outlined'} onClick={() => onSelect(selected === tag ? null : tag)} />
      ))}
      {selected !== null && (
        <Stack direction="row" alignItems="center" gap={1} sx={{ ml: { sm: 'auto' } }}>
          <Typography variant="body2" color="text.secondary">{t('count', { n: count })}</Typography>
          {onSwitchAll && <Button size="small" variant="outlined" onClick={() => onSwitchAll(true)}>{t('allOn')}</Button>}
          {onSwitchAll && <Button size="small" variant="outlined" onClick={() => onSwitchAll(false)}>{t('allOff')}</Button>}
        </Stack>
      )}
    </Stack>
  );
}
