import { Component, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink, ActivatedRoute, Router } from '@angular/router';
import { DatePipe, DecimalPipe } from '@angular/common';
import { TranslateModule } from '@ngx-translate/core';
import { InvoiceService } from '@core/services/invoice.service';
import { InvoiceSummary, InvoiceStatus, InvoiceQueryParams } from '@core/models/invoice.model';

@Component({
  selector: 'app-invoice-list',
  standalone: true,
  imports: [FormsModule, RouterLink, DatePipe, DecimalPipe, TranslateModule],
  template: `
    <div class="page-container">
      <div class="flex-between mb-4">
        <h2>{{ 'invoiceList.title' | translate }}</h2>
        <a routerLink="/scan" class="btn btn-primary">{{ 'invoiceList.scanNew' | translate }}</a>
      </div>

      <!-- Filters -->
      <div class="card">
        <div class="filter-row">
          <input
            class="form-control"
            [placeholder]="'invoiceList.searchPlaceholder' | translate"
            [(ngModel)]="search"
            (input)="onSearchChange()"
            style="flex: 1"
          />
          <select class="form-control" [(ngModel)]="statusFilter" (change)="loadInvoices()" style="width: 180px">
            <option value="">{{ 'invoiceList.filterAllStatuses' | translate }}</option>
            <option value="Draft">{{ 'status.Draft' | translate }}</option>
            <option value="NeedReview">{{ 'status.NeedReview' | translate }}</option>
            <option value="Verified">{{ 'status.Verified' | translate }}</option>
            <option value="Exported">{{ 'status.Exported' | translate }}</option>
            <option value="Cancelled">{{ 'status.Cancelled' | translate }}</option>
          </select>
        </div>
      </div>

      <!-- Results -->
      <div class="card">
        @if (loading()) {
          <p class="text-muted text-center">{{ 'common.loading' | translate }}</p>
        } @else if (invoices().length === 0) {
          <p class="text-muted text-center" style="padding: 40px 0">
            {{ 'invoiceList.empty' | translate }} <a routerLink="/scan">{{ 'invoiceList.emptyCta' | translate }}</a> {{ 'invoiceList.emptyCtaSuffix' | translate }}
          </p>
        } @else {
          <table class="data-table">
            <thead>
              <tr>
                <th>{{ 'invoiceList.columns.invoiceNumber' | translate }}</th>
                <th>{{ 'invoiceList.columns.date' | translate }}</th>
                <th>{{ 'invoiceList.columns.seller' | translate }}</th>
                <th>{{ 'invoiceList.columns.buyer' | translate }}</th>
                <th class="text-right">{{ 'invoiceList.columns.total' | translate }}</th>
                <th>{{ 'invoiceList.columns.status' | translate }}</th>
                <th>{{ 'invoiceList.columns.source' | translate }}</th>
              </tr>
            </thead>
            <tbody>
              @for (inv of invoices(); track inv.id) {
                <tr style="cursor: pointer" (click)="goToDetail(inv.id)">
                  <td>
                    <strong>{{ inv.soHoaDon || '---' }}</strong>
                    @if (inv.kyHieuHoaDon) {
                      <br /><span class="text-sm text-muted">{{ inv.kyHieuHoaDon }}</span>
                    }
                  </td>
                  <td>{{ inv.ngayLap | date:'dd/MM/yyyy' }}</td>
                  <td>
                    {{ inv.nguoiBan_Ten || '---' }}
                    @if (inv.nguoiBan_MaSoThue) {
                      <br /><span class="text-sm text-muted">{{ 'invoiceList.taxCodePrefix' | translate }}: {{ inv.nguoiBan_MaSoThue }}</span>
                    }
                  </td>
                  <td>
                    {{ inv.nguoiMua_Ten || '---' }}
                    @if (inv.nguoiMua_MaSoThue) {
                      <br /><span class="text-sm text-muted">{{ 'invoiceList.taxCodePrefix' | translate }}: {{ inv.nguoiMua_MaSoThue }}</span>
                    }
                  </td>
                  <td class="text-right">
                    @if (inv.tongTienThanhToan) {
                      {{ inv.tongTienThanhToan | number:'1.0-0' }}
                    } @else {
                      ---
                    }
                  </td>
                  <td>
                    <span class="badge" [class]="getStatusClass(inv.trangThai)">
                      {{ 'status.' + inv.trangThai | translate }}
                    </span>
                    @if (inv.needsManualCorrection) {
                      <span class="badge badge-need-review" style="margin-left: 4px">!</span>
                    }
                  </td>
                  <td>
                    <span class="text-sm">{{ (inv.isOcrExtracted ? 'invoiceList.source.ocr' : 'invoiceList.source.manual') | translate }}</span>
                  </td>
                </tr>
              }
            </tbody>
          </table>

          <!-- Pagination -->
          <div class="flex-between mt-4">
            <span class="text-sm text-muted">
              {{
                'invoiceList.pagination.showing' | translate:{
                  from: (page - 1) * pageSize + 1,
                  to: Math.min(page * pageSize, totalCount()),
                  total: totalCount()
                }
              }}
            </span>
            <div class="flex gap-2">
              <button class="btn btn-secondary btn-sm" (click)="prevPage()" [disabled]="page <= 1">
                {{ 'common.previous' | translate }}
              </button>
              <button
                class="btn btn-secondary btn-sm"
                (click)="nextPage()"
                [disabled]="page * pageSize >= totalCount()"
              >
                {{ 'common.next' | translate }}
              </button>
            </div>
          </div>
        }
      </div>
    </div>
  `,
  styles: [`
    .filter-row {
      display: flex;
      gap: 12px;
      align-items: center;
    }
  `],
})
export class InvoiceListComponent implements OnInit {
  invoices = signal<InvoiceSummary[]>([]);
  totalCount = signal(0);
  loading = signal(false);

  search = '';
  statusFilter = '';
  page = 1;
  pageSize = 20;

  Math = Math; // expose to template

  private searchTimeout: any;

  constructor(
    private invoiceService: InvoiceService,
    private route: ActivatedRoute,
    private router: Router
  ) {}

  ngOnInit() {
    // Read query params (e.g., from dashboard "Review Flagged" link)
    this.route.queryParams.subscribe((params) => {
      if (params['trangThai']) {
        this.statusFilter = params['trangThai'];
      }
      this.loadInvoices();
    });
  }

  loadInvoices() {
    this.loading.set(true);

    const query: InvoiceQueryParams = {
      page: this.page,
      pageSize: this.pageSize,
      sortDesc: true,
    };

    if (this.search) query.search = this.search;
    if (this.statusFilter) query.trangThai = this.statusFilter as InvoiceStatus;

    this.invoiceService.list(query).subscribe({
      next: (res) => {
        this.invoices.set(res.items);
        this.totalCount.set(res.totalCount);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  onSearchChange() {
    clearTimeout(this.searchTimeout);
    this.searchTimeout = setTimeout(() => {
      this.page = 1;
      this.loadInvoices();
    }, 300);
  }

  goToDetail(id: string) {
    this.router.navigate(['/invoices', id]);
  }

  prevPage() {
    if (this.page > 1) {
      this.page--;
      this.loadInvoices();
    }
  }

  nextPage() {
    if (this.page * this.pageSize < this.totalCount()) {
      this.page++;
      this.loadInvoices();
    }
  }

  getStatusClass(status: InvoiceStatus): string {
    const map: Record<string, string> = {
      Draft: 'badge-draft',
      NeedReview: 'badge-need-review',
      Verified: 'badge-verified',
      Exported: 'badge-exported',
      Cancelled: 'badge-cancelled',
    };
    return map[status] || 'badge-draft';
  }
}
