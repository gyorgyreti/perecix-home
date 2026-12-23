import { Chip } from '@mui/material';
import { ApiError, useI18n, useMessages, type AccessLevel, type AppNotification } from '@george-home/shared-ui';
import { useCallback } from 'react';
import { accountMessages } from '../accountMessages';
import { appMessages } from '../messages';

type AccountKey = keyof typeof accountMessages.hu;

/** Account texts plus the helpers every account screen needs. */
export function useAccountText() {
  const t = useMessages(accountMessages);
  const app = useMessages(appMessages);
  const { locale } = useI18n();

  const level = useCallback((value: AccessLevel | null | undefined) =>
    value === 'control' ? t('levelControl') : value === 'view' ? t('levelView') : t('levelNone'), [t]);

  /** "Device (Controller)" or "Controller". */
  const item = useCallback((target: string, targetName: string | null | undefined, deviceName?: string | null) => {
    const location = targetName ?? target;
    return deviceName ? `${deviceName} (${location})` : location;
  }, []);

  /** The central's refusal in the user's language where its code is known. */
  const error = useCallback((reason: unknown) => {
    if (reason instanceof ApiError && reason.code) {
      const key = `error_${reason.code}` as AccountKey;
      if (key in accountMessages.hu) return t(key);
      if (reason.code === 'forbidden') return t('errorForbidden');
    }
    return reason instanceof Error ? reason.message : app('errorGeneric');
  }, [t, app]);

  /** Field error of a form (e.g. "email": "email_taken") in the user's language. */
  const fieldError = useCallback((reason: unknown, field: string) => {
    if (!(reason instanceof ApiError) || !reason.fieldErrors?.[field]) return undefined;
    const key = `error_${reason.fieldErrors[field]}` as AccountKey;
    return key in accountMessages.hu ? t(key) : reason.fieldErrors[field];
  }, [t]);

  /** A mail sending error code ("auth_failed" …) in words. */
  const codeText = useCallback((code: string) => {
    const key = `error_mail_${code}` as AccountKey;
    return key in accountMessages.hu ? t(key) : code;
  }, [t]);

  const notification = useCallback((entry: AppNotification) => {
    const data = entry.data;
    // An automation's alert carries its own words: the automation's name and the admin's message.
    if (entry.kind === 'automation') return { title: data.name ?? '', body: data.text ?? '' };
    const values = {
      name: data.name ?? '', email: data.email ?? '', user: data.user_name ?? '',
      item: item(data.target ?? '', data.target_name, data.device_name),
      level: level(data.level as AccessLevel | undefined).toLowerCase(),
      message: data.message ? t('n_message', { message: data.message }) : '',
    };
    const kind = entry.kind === 'role_changed' ? (data.role === 'admin' ? 'role_admin' : 'role_user') : entry.kind;
    const titleKey = `n_${kind}_title` as AccountKey;
    const bodyKey = `n_${kind}_body` as AccountKey;
    if (!(titleKey in accountMessages.hu)) return { title: entry.kind, body: '' };
    return { title: t(titleKey, values), body: t(bodyKey, values) };
  }, [t, item, level]);

  const dateTime = useCallback((seconds: number) =>
    new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' }).format(seconds * 1000), [locale]);

  const ago = useCallback((seconds: number) => {
    const diff = Math.round(seconds - Date.now() / 1000);
    const format = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
    const abs = Math.abs(diff);
    if (abs < 60) return format.format(0, 'second');
    if (abs < 3600) return format.format(Math.round(diff / 60), 'minute');
    if (abs < 86400) return format.format(Math.round(diff / 3600), 'hour');
    return format.format(Math.round(diff / 86400), 'day');
  }, [locale]);

  return { t, level, item, error, fieldError, notification, dateTime, ago, codeText };
}

export function LevelChip({ level }: { level: AccessLevel | null | undefined }) {
  const { level: label } = useAccountText();
  return <Chip size="small" variant={level === 'control' ? 'filled' : 'outlined'}
    color={level === 'control' ? 'primary' : 'default'} label={label(level)} />;
}
