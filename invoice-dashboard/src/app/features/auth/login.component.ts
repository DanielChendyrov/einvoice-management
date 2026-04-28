import { Component, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { AuthService } from '@core/services/auth.service';
import { LanguageSwitcherComponent } from '../../shared/language-switcher.component';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [FormsModule, TranslateModule, LanguageSwitcherComponent],
  template: `
    <div class="login-page">
      <div class="login-card card">
        <div class="login-head">
          <div>
            <h1>{{ 'app.title' | translate }}</h1>
            <p class="text-muted">{{ 'login.subtitle' | translate }}</p>
          </div>
          <app-language-switcher />
        </div>

        @if (error()) {
          <div class="alert alert-error">{{ error() }}</div>
        }

        <form (ngSubmit)="onLogin()">
          <div class="form-group">
            <label for="username">{{ 'login.username' | translate }}</label>
            <input
              id="username"
              class="form-control"
              [(ngModel)]="username"
              name="username"
              [placeholder]="'login.usernamePlaceholder' | translate"
              required
            />
          </div>

          <div class="form-group">
            <label for="password">{{ 'login.password' | translate }}</label>
            <input
              id="password"
              type="password"
              class="form-control"
              [(ngModel)]="password"
              name="password"
              [placeholder]="'login.passwordPlaceholder' | translate"
              required
            />
          </div>

          <button class="btn btn-primary" style="width: 100%" [disabled]="loading()">
            {{ (loading() ? 'login.signingIn' : 'login.signIn') | translate }}
          </button>
        </form>

        <p class="text-sm text-muted" style="margin-top: 16px; text-align: center">
          {{ 'login.defaultHint' | translate }}
        </p>
      </div>
    </div>
  `,
  styles: [`
    .login-page {
      display: flex;
      justify-content: center;
      align-items: center;
      min-height: 100vh;
      background: var(--gray-50);
    }
    .login-card {
      width: 100%;
      max-width: 400px;
    }
    .login-head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      margin-bottom: 24px;
      gap: 12px;
    }
    .login-card h1 {
      font-size: 24px;
      margin-bottom: 4px;
    }
    .login-card .login-head p {
      margin: 0;
    }
  `],
})
export class LoginComponent {
  username = '';
  password = '';
  loading = signal(false);
  error = signal('');

  constructor(
    private auth: AuthService,
    private router: Router,
    private translate: TranslateService
  ) {
    // If already logged in, redirect
    if (auth.isLoggedIn()) {
      router.navigate(['/dashboard']);
    }
  }

  onLogin() {
    this.error.set('');
    this.loading.set(true);

    this.auth.login(this.username, this.password).subscribe({
      next: () => {
        this.router.navigate(['/dashboard']);
      },
      error: (err) => {
        this.loading.set(false);
        // Prefer the server's localized message; fall back to our own key.
        const fallback = this.translate.instant('login.errorGeneric');
        this.error.set(err.error?.message || fallback);
      },
    });
  }
}
