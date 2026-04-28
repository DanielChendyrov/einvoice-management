import { Component } from '@angular/core';
import { RouterOutlet, RouterLink, RouterLinkActive } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { AuthService } from '@core/services/auth.service';
import { LanguageSwitcherComponent } from './shared/language-switcher.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, TranslateModule, LanguageSwitcherComponent],
  template: `
    @if (auth.isLoggedIn()) {
      <nav class="navbar">
        <div class="nav-brand">
          <a routerLink="/dashboard">{{ 'app.title' | translate }}</a>
        </div>
        <div class="nav-links">
          <a routerLink="/dashboard" routerLinkActive="active">{{ 'app.nav.dashboard' | translate }}</a>
          <a routerLink="/invoices" routerLinkActive="active">{{ 'app.nav.invoices' | translate }}</a>
          <a routerLink="/scan" routerLinkActive="active">{{ 'app.nav.scan' | translate }}</a>
        </div>
        <div class="nav-user">
          <app-language-switcher />
          <span class="user-name">{{ auth.user()?.fullName || auth.user()?.username }}</span>
          <button class="btn btn-secondary btn-sm" (click)="auth.logout()">{{ 'app.nav.logout' | translate }}</button>
        </div>
      </nav>
    }
    <main>
      <router-outlet />
    </main>
  `,
  styles: [`
    .navbar {
      display: flex;
      align-items: center;
      padding: 0 24px;
      height: 56px;
      background: white;
      border-bottom: 1px solid var(--gray-200);
      gap: 32px;
    }
    .nav-brand a {
      font-size: 18px;
      font-weight: 700;
      color: var(--primary);
      text-decoration: none;
    }
    .nav-links {
      display: flex;
      gap: 4px;
    }
    .nav-links a {
      padding: 6px 12px;
      border-radius: 6px;
      font-size: 14px;
      font-weight: 500;
      color: var(--gray-700);
      text-decoration: none;
      transition: background 0.15s;
    }
    .nav-links a:hover { background: var(--gray-100); }
    .nav-links a.active { background: var(--gray-100); color: var(--primary); }
    .nav-user {
      margin-left: auto;
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .user-name {
      font-size: 14px;
      color: var(--gray-500);
    }
  `],
})
export class AppComponent {
  constructor(public auth: AuthService) {}
}
