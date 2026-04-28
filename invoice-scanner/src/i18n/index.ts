import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Localization from 'expo-localization';

import en from '../locales/en.json';
import vi from '../locales/vi.json';

export type SupportedLanguage = 'vi' | 'en';

export const SUPPORTED_LANGUAGES: SupportedLanguage[] = ['vi', 'en'];
export const DEFAULT_LANGUAGE: SupportedLanguage = 'vi';
const STORAGE_KEY = 'invoice_scanner.language';

/**
 * Pick the initial language in this order:
 *   1. Previously saved user choice (AsyncStorage).
 *   2. Device locale from expo-localization, if it's one we support.
 *   3. Fallback to {@link DEFAULT_LANGUAGE}.
 */
async function resolveInitialLanguage(): Promise<SupportedLanguage> {
  try {
    const saved = await AsyncStorage.getItem(STORAGE_KEY);
    if (saved && (SUPPORTED_LANGUAGES as string[]).includes(saved)) {
      return saved as SupportedLanguage;
    }
  } catch {
    // AsyncStorage may be unavailable on a fresh install; fall through.
  }

  // expo-localization returns the user's preference list. Grab the first
  // two-letter code (e.g. "vi-VN" → "vi") that we support.
  const locales = Localization.getLocales?.() ?? [];
  for (const locale of locales) {
    const code = (locale.languageCode ?? '').toLowerCase() as SupportedLanguage;
    if ((SUPPORTED_LANGUAGES as string[]).includes(code)) return code;
  }

  return DEFAULT_LANGUAGE;
}

/**
 * Initialise i18next once at app start. Returns the instance, which is the
 * same singleton <code>i18n</code> that <code>react-i18next</code> uses.
 */
export async function initI18n() {
  if (i18n.isInitialized) return i18n;

  const lng = await resolveInitialLanguage();

  await i18n
    .use(initReactI18next)
    .init({
      resources: {
        vi: { translation: vi },
        en: { translation: en },
      },
      lng,
      fallbackLng: DEFAULT_LANGUAGE,
      // React already escapes output, so turning off i18next's escaping is
      // both safer and slightly faster here.
      interpolation: { escapeValue: false },
      // Disable Intl.PluralRules compatibility because it's not available on
      // Hermes by default; we don't currently use plurals anyway.
      compatibilityJSON: 'v4',
    });

  return i18n;
}

/**
 * Change the active language and persist it.
 */
export async function setLanguage(lang: SupportedLanguage) {
  if (!(SUPPORTED_LANGUAGES as string[]).includes(lang)) return;
  await i18n.changeLanguage(lang);
  try {
    await AsyncStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // Non-fatal if we can't persist — the session will still use `lang`.
  }
}

/**
 * Current active language (synchronous read; safe after `initI18n()`).
 */
export function getLanguage(): SupportedLanguage {
  return (i18n.language?.split('-')[0] as SupportedLanguage) || DEFAULT_LANGUAGE;
}

export default i18n;
