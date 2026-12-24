import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';

export type Language = 'hu' | 'en';

export const LANGUAGES: readonly { code: Language; label: string }[] = [
  { code: 'hu', label: 'Magyar' },
  { code: 'en', label: 'English' },
];

const LOCALES: Record<Language, string> = { hu: 'hu-HU', en: 'en-GB' };

/** A text in every supported language, e.g. a device kind's label. */
export type Localized = Record<Language, string>;

type Dictionary<K extends string> = Record<K, string>;
/** Both languages must define the same keys; TypeScript reports a missing one. */
export type Messages<K extends string> = { hu: Dictionary<K>; en: Dictionary<K> };
export type Translate<K extends string> = (key: K, vars?: Record<string, string | number>) => string;

export function defineMessages<K extends string>(messages: Messages<K>): Messages<K> {
  return messages;
}

interface I18nContextValue {
  language: Language;
  locale: string;
  setLanguage: (language: Language) => void;
}

/** The UI's language as a locale, for numbers and dates outside React's context ("12,8" in Hungarian, "12.8" in
 * English), whatever the browser's own language is. Set by the I18nProvider. */
let currentLocale = LOCALES.hu;
export const uiLocale = () => currentLocale;

const I18nContext = createContext<I18nContextValue>({ language: 'hu', locale: LOCALES.hu, setLanguage: () => undefined });

export function I18nProvider({ language, onLanguageChange, children }: {
  language: Language; onLanguageChange: (language: Language) => void; children: ReactNode;
}) {
  currentLocale = LOCALES[language];
  const value = useMemo(() => ({ language, locale: LOCALES[language], setLanguage: onLanguageChange }), [language, onLanguageChange]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  return useContext(I18nContext);
}

function interpolate(text: string, vars?: Record<string, string | number>) {
  return vars ? text.replace(/\{(\w+)\}/g, (match, name: string) => (name in vars ? String(vars[name]) : match)) : text;
}

/** Translator for a given language, for code that runs outside the provider. */
export function translator<K extends string>(messages: Messages<K>, language: Language): Translate<K> {
  return (key, vars) => interpolate(messages[language][key] ?? messages.hu[key] ?? key, vars);
}

/** Translator for one message set in the current language: t('key', { n: 3 }). */
export function useMessages<K extends string>(messages: Messages<K>): Translate<K> {
  const { language } = useI18n();
  return useCallback((key: K, vars?: Record<string, string | number>) =>
    interpolate(messages[language][key] ?? messages.hu[key] ?? key, vars), [language, messages]);
}

/** A text in the language's own quotation marks: a user's own words inside a sentence. */
export function quoted(text: string, language: string): string {
  return language === 'hu' ? `„${text}”` : `“${text}”`;
}

export function useLocalized() {
  const { language } = useI18n();
  return useCallback((text: Localized) => text[language] ?? text.hu, [language]);
}

/** Browser language as a starting point before the account's choice is known. */
export function browserLanguage(): Language {
  const languages = typeof navigator === 'undefined' ? [] : navigator.languages ?? [navigator.language];
  for (const language of languages) {
    if (language.toLowerCase().startsWith('hu')) return 'hu';
    if (language.toLowerCase().startsWith('en')) return 'en';
  }
  return 'hu';
}

export function isLanguage(value: unknown): value is Language {
  return value === 'hu' || value === 'en';
}
