import { Component, inject } from '@angular/core';
import { TranslateModule } from '@ngx-translate/core';
import { LanguageService, SupportedLanguage } from '@core/services/language.service';

/**
 * Compact language toggle shown in the nav header (and reusable elsewhere).
 * Renders a button per supported language; the active one is highlighted.
 */
@Component({
  selector: 'app-language-switcher',
  standalone: true,
  imports: [TranslateModule],
  template: `
    <div class="lang-switcher" role="group" [attr.aria-label]="'app.language.label' | translate">
      @for (lang of languages; track lang) {
        <button
          type="button"
          class="lang-btn"
          [class.active]="lang === language.current()"
          [attr.aria-pressed]="lang === language.current()"
          (click)="select(lang)"
        >
          {{ lang.toUpperCase() }}
        </button>
      }
    </div>
  `,
  styles: [`
    .lang-switcher {
      display: inline-flex;
      border: 1px solid var(--gray-200);
      border-radius: 6px;
      overflow: hidden;
      background: white;
    }
    .lang-btn {
      padding: 4px 10px;
      font-size: 12px;
      font-weight: 600;
      color: var(--gray-500);
      background: transparent;
      border: none;
      cursor: pointer;
      transition: background 0.15s, color 0.15s;
    }
    .lang-btn + .lang-btn {
      border-left: 1px solid var(--gray-200);
    }
    .lang-btn:hover {
      background: var(--gray-100);
    }
    .lang-btn.active {
      background: var(--primary);
      color: white;
    }
  `],
})
export class LanguageSwitcherComponent {
  language = inject(LanguageService);
  readonly languages: SupportedLanguage[] = this.language.supported();

  select(lang: SupportedLanguage): void {
    this.language.use(lang);
  }
}
