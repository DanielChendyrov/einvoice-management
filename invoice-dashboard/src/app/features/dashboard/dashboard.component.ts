import { Component, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { InvoiceService } from '@core/services/invoice.service';
import { DashboardStats } from '@core/models/invoice.model';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [RouterLink, TranslateModule],
  template: `
    <div class="page-container">
      <div class="flex-between mb-4">
        <h2>{{ 'dashboard.title' | translate }}</h2>
        <a routerLink="/scan" class="btn btn-primary">{{ 'dashboard.scanInvoice' | translate }}</a>
      </div>

      @if (stats()) {
        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-number">{{ stats()!.totalInvoices }}</div>
            <div class="stat-label">{{ 'dashboard.stats.totalInvoices' | translate }}</div>
          </div>
          <div class="stat-card stat-warning">
            <div class="stat-number">{{ stats()!.needReview }}</div>
            <div class="stat-label">{{ 'dashboard.stats.needReview' | translate }}</div>
          </div>
          <div class="stat-card stat-success">
            <div class="stat-number">{{ stats()!.verified }}</div>
            <div class="stat-label">{{ 'dashboard.stats.verified' | translate }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-number">{{ stats()!.exported }}</div>
            <div class="stat-label">{{ 'dashboard.stats.exported' | translate }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-number">{{ stats()!.pendingScans }}</div>
            <div class="stat-label">{{ 'dashboard.stats.scansInProgress' | translate }}</div>
          </div>
          <div class="stat-card stat-danger">
            <div class="stat-number">{{ stats()!.failedScans }}</div>
            <div class="stat-label">{{ 'dashboard.stats.failedScans' | translate }}</div>
          </div>
        </div>

        <div class="card mt-4">
          <h3 style="margin-bottom: 12px">{{ 'dashboard.quickActions.title' | translate }}</h3>
          <div class="flex gap-2">
            <a routerLink="/scan" class="btn btn-primary">{{ 'dashboard.quickActions.uploadImage' | translate }}</a>
            <a routerLink="/invoices" [queryParams]="{ trangThai: 'NeedReview' }" class="btn btn-secondary">
              {{ 'dashboard.quickActions.reviewFlagged' | translate:{ count: stats()!.needReview } }}
            </a>
            <a routerLink="/invoices" class="btn btn-secondary">{{ 'dashboard.quickActions.viewAll' | translate }}</a>
          </div>
        </div>

        @if (stats()!.avgProcessingTimeMs > 0) {
          <div class="card mt-4">
            <h3 style="margin-bottom: 8px">{{ 'dashboard.ocr.title' | translate }}</h3>
            <p class="text-muted text-sm">
              {{
                'dashboard.ocr.summary' | translate:{
                  seconds: (stats()!.avgProcessingTimeMs / 1000).toFixed(1),
                  ocrExtracted: stats()!.ocrExtracted,
                  manual: stats()!.manuallyCreated
                }
              }}
            </p>
          </div>
        }
      } @else {
        <p class="text-muted">{{ 'dashboard.loadingStats' | translate }}</p>
      }
    </div>
  `,
  styles: [`
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
      gap: 16px;
    }
    .stat-card {
      background: white;
      border: 1px solid var(--gray-200);
      border-radius: var(--radius);
      padding: 20px;
      text-align: center;
    }
    .stat-number {
      font-size: 32px;
      font-weight: 700;
      color: var(--gray-900);
    }
    .stat-label {
      font-size: 13px;
      color: var(--gray-500);
      margin-top: 4px;
    }
    .stat-warning .stat-number { color: var(--warning); }
    .stat-success .stat-number { color: var(--success); }
    .stat-danger .stat-number { color: var(--danger); }
  `],
})
export class DashboardComponent implements OnInit {
  stats = signal<DashboardStats | null>(null);

  constructor(private invoiceService: InvoiceService) {}

  ngOnInit() {
    this.invoiceService.getStats().subscribe({
      next: (data) => this.stats.set(data),
      error: (err) => console.error('Failed to load stats', err),
    });
  }
}
