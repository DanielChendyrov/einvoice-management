import { Injectable, inject, signal } from '@angular/core';
import { TranslateService } from '@ngx-translate/core';

export type SupportedLanguage = 'vi' | 'en';

const SUPPORTED_LANGUAGES: SupportedLanguage[] = ['vi', 'en'];
const STORAGE_KEY = 'invoice_dashboard.language';
const DEFAULT_LANGUAGE: SupportedLanguage = 'vi';

/**
 * Central place to read and change the dashboard's language.
 *
 * - Remembers the user's choice in localStorage (no backend round-trip).
 * - Falls back to the browser language, then to the default (vi).
 * - Exposes a signal so components can reactively show the current language
 *   without subscribing to ngx-translate events directly.
 */
@Injectable({ providedIn: 'root' })
export class LanguageService {
  private translate = inject(TranslateService);

  readonly current = signal<SupportedLanguage>(DEFAULT_LANGUAGE);

  /**
   * Initialise ngx-translate with the supported languages and activate the
   * user's preferred one. Call this once at app bootstrap.
   */
  init(): void {
    this.translate.addLangs(SUPPORTED_LANGUAGES);
    this.translate.setFallbackLang(DEFAULT_LANGUAGE);

    const saved = this.readSaved();
    const browser = this.translate.getBrowserLang() as SupportedLanguage | undefined;
    const initial = saved ?? (browser && SUPPORTED_LANGUAGES.includes(browser) ? browser : DEFAULT_LANGUAGE);

    this.use(initial);
  }

  /**
   * Switch to <code>lang</code>, persist the choice, and update the signal.
   */
  use(lang: SupportedLanguage): void {
    if (!SUPPORTED_LANGUAGES.includes(lang)) return;
    this.translate.use(lang);
    this.current.set(lang);
    this.persist(lang);
  }

  supported(): SupportedLanguage[] {
    return [...SUPPORTED_LANGUAGES];
  }

  private readSaved(): SupportedLanguage | null {
    try {
      const v = localStorage.getItem(STORAGE_KEY);
      return v && SUPPORTED_LANGUAGES.includes(v as SupportedLanguage)
        ? (v as SupportedLanguage)
        : null;
    } catch {
      return null;
    }
  }

  private persist(lang: SupportedLanguage): void {
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // localStorage may be unavailable (private mode, quota); ignore.
    }
  }
}
