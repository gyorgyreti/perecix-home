import { useCallback, useEffect, useState } from 'react';
import { useMessages } from '../i18n';
import { platformMessages } from '../messages';

/**
 * Seconds an item has been offline, or null while online. Only transitions
 * seen in this session are timed: an item that is already offline on page
 * load has an unknown start, so it returns null.
 */
export function useOfflineSince(online: boolean) {
  const [since, setSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [seenOnline, setSeenOnline] = useState(online);

  useEffect(() => {
    if (online) {
      setSince(null);
      setSeenOnline(true);
    } else if (seenOnline) {
      setSince(Date.now());
      setNow(Date.now());
    }
  }, [online]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (since === null) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [since]);

  return since === null ? null : Math.max(0, Math.floor((now - since) / 1000));
}

/** "12 mp" / "3 min" … in the current language. */
export function useDurationText() {
  const t = useMessages(platformMessages);
  return useCallback((seconds: number) => seconds < 60 ? t('seconds', { n: seconds })
    : seconds < 3600 ? t('minutes', { n: Math.floor(seconds / 60) }) : t('hours', { n: Math.floor(seconds / 3600) }), [t]);
}
