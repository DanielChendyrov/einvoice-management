import { Component, OnInit, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe, DecimalPipe } from '@angular/common';
import { TranslateModule } from '@ngx-translate/core';
import { InvoiceService } from '@core/services/invoice.service';
import { ScanService } from '@core/services/scan.service';
import { InvoiceDetail } from '@core/models/invoice.model';

@Component({
  selector: 'app-invoice-detail',
  standalone: true,
  imports: [RouterLink, DatePipe, DecimalPipe, TranslateModule],
  template: `
    <div class="page-container">
      @if (invoice()) {
        <div class="flex-between mb-4">
          <div>
            <a routerLink="/invoices" class="text-sm">{{ 'invoiceDetail.backToList' | translate }}</a>
            <h2 style="margin-top: 4px">
              {{ 'invoiceDetail.heading' | translate:{ number: invoice()!.soHoaDon || ('invoiceDetail.noNumber' | translate) } }}
              @if (invoice()!.kyHieuHoaDon) {
                <span class="text-muted" style="font-size: 16px; font-weight: 400">
                  &middot; {{ invoice()!.kyHieuHoaDon }}
                </span>
              }
            </h2>
          </div>
          <div class="flex gap-2">
            <a [routerLink]="['/invoices', invoice()!.id, 'edit']" class="btn btn-primary">{{ 'common.edit' | translate }}</a>
            @if (invoice()!.trangThai === 'Draft' || invoice()!.trangThai === 'NeedReview') {
              <button class="btn btn-secondary" (click)="markVerified()">{{ 'invoiceDetail.markVerified' | translate }}</button>
            }
          </div>
        </div>

        @if (invoice()!.needsManualCorrection) {
          <div class="alert alert-error">
            {{ 'invoiceDetail.needsManualCorrection' | translate }}
          </div>
        }

        <!-- OCR info -->
        @if (invoice()!.scanJob) {
          <div class="card">
            <h3 style="margin-bottom: 8px">{{ 'invoiceDetail.scanInfo.title' | translate }}</h3>
            <div class="info-grid">
              <div><span class="label">{{ 'invoiceDetail.scanInfo.sourceFile' | translate }}</span> {{ invoice()!.scanJob!.originalFileName }}</div>
              <div><span class="label">{{ 'invoiceDetail.scanInfo.ocrConfidence' | translate }}</span> {{ (invoice()!.scanJob!.ocrConfidenceScore! * 100).toFixed(0) }}%</div>
              <div><span class="label">{{ 'invoiceDetail.scanInfo.processingTime' | translate }}</span> {{ invoice()!.scanJob!.processingTimeMs }}ms</div>
            </div>
            @if (invoice()!.scanJobId) {
              <div style="margin-top: 12px">
                <img
                  [src]="getImageUrl()"
                  alt="Scanned invoice"
                  style="max-width: 100%; max-height: 400px; border: 1px solid var(--gray-200); border-radius: 4px"
                  (error)="imageError = true"
                />
              </div>
            }
          </div>
        }

        <!-- Invoice header info -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceDetail.sections.details' | translate }}</h3>
          <div class="detail-grid">
            <div class="detail-section">
              <h4>{{ 'invoiceDetail.sections.general' | translate }}</h4>
              <div><span class="label">{{ 'invoiceDetail.fields.date' | translate }}</span> {{ invoice()!.ngayLap | date:'dd/MM/yyyy' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.payment' | translate }}</span> {{ invoice()!.hinhThucThanhToan || '---' }}</div>
              <div>
                <span class="label">{{ 'invoiceDetail.fields.status' | translate }}</span>
                <span class="badge" [class]="'badge-' + invoice()!.trangThai.toLowerCase()">
                  {{ 'status.' + invoice()!.trangThai | translate }}
                </span>
              </div>
            </div>

            <div class="detail-section">
              <h4>{{ 'invoiceDetail.sections.seller' | translate }}</h4>
              <div><span class="label">{{ 'invoiceDetail.fields.name' | translate }}</span> {{ invoice()!.nguoiBan_Ten || '---' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.taxCode' | translate }}</span> {{ invoice()!.nguoiBan_MaSoThue || '---' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.address' | translate }}</span> {{ invoice()!.nguoiBan_DiaChi || '---' }}</div>
            </div>

            <div class="detail-section">
              <h4>{{ 'invoiceDetail.sections.buyer' | translate }}</h4>
              <div><span class="label">{{ 'invoiceDetail.fields.name' | translate }}</span> {{ invoice()!.nguoiMua_Ten || '---' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.taxCode' | translate }}</span> {{ invoice()!.nguoiMua_MaSoThue || '---' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.address' | translate }}</span> {{ invoice()!.nguoiMua_DiaChi || '---' }}</div>
              <div><span class="label">{{ 'invoiceDetail.fields.contact' | translate }}</span> {{ invoice()!.nguoiMua_TenNguoiMua || '---' }}</div>
            </div>
          </div>
        </div>

        <!-- Line items -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceDetail.sections.lineItems' | translate }}</h3>
          @if (invoice()!.chiTietHangHoa.length > 0) {
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width: 50px">{{ 'invoiceDetail.lineItems.number' | translate }}</th>
                  <th>{{ 'invoiceDetail.lineItems.description' | translate }}</th>
                  <th>{{ 'invoiceDetail.lineItems.unit' | translate }}</th>
                  <th class="text-right">{{ 'invoiceDetail.lineItems.qty' | translate }}</th>
                  <th class="text-right">{{ 'invoiceDetail.lineItems.unitPrice' | translate }}</th>
                  <th class="text-right">{{ 'invoiceDetail.lineItems.amount' | translate }}</th>
                </tr>
              </thead>
              <tbody>
                @for (item of invoice()!.chiTietHangHoa; track item.id) {
                  <tr>
                    <td>{{ item.stt }}</td>
                    <td>{{ item.tenHangHoa }}</td>
                    <td>{{ item.donViTinh }}</td>
                    <td class="text-right">{{ item.soLuong | number:'1.0-2' }}</td>
                    <td class="text-right">{{ item.donGia | number:'1.0-0' }}</td>
                    <td class="text-right">{{ item.thanhTien | number:'1.0-0' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          } @else {
            <p class="text-muted">{{ 'invoiceDetail.lineItems.empty' | translate }}</p>
          }

          <!-- Totals -->
          <div class="totals-section">
            <div class="total-row">
              <span>{{ 'invoiceDetail.totals.subtotal' | translate }}</span>
              <span>{{ invoice()!.tongTienChuaThue | number:'1.0-0' }}</span>
            </div>
            <div class="total-row">
              <span>{{ 'invoiceDetail.totals.vat' | translate:{ rate: invoice()!.thueSuat } }}</span>
              <span>{{ invoice()!.tienThueGTGT | number:'1.0-0' }}</span>
            </div>
            <div class="total-row total-grand">
              <span>{{ 'invoiceDetail.totals.grandTotal' | translate }}</span>
              <span>{{ invoice()!.tongTienThanhToan | number:'1.0-0' }}</span>
            </div>
            @if (invoice()!.soTienBangChu) {
              <div class="text-sm text-muted" style="text-align: right; margin-top: 4px">
                {{ invoice()!.soTienBangChu }}
              </div>
            }
          </div>
        </div>
      } @else if (loading()) {
        <p class="text-muted">{{ 'invoiceDetail.loading' | translate }}</p>
      } @else {
        <div class="alert alert-error">{{ 'invoiceDetail.notFound' | translate }}</div>
      }
    </div>
  `,
  styles: [`
    .detail-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 24px;
    }
    .detail-section h4 {
      font-size: 14px;
      color: var(--gray-500);
      text-transform: uppercase;
      letter-spacing: 0.5px;
      margin-bottom: 8px;
    }
    .detail-section div {
      font-size: 14px;
      margin-bottom: 4px;
    }
    .label {
      color: var(--gray-500);
      margin-right: 4px;
    }
    .info-grid {
      display: flex;
      gap: 24px;
      font-size: 14px;
    }
    .totals-section {
      margin-top: 16px;
      padding-top: 16px;
      border-top: 2px solid var(--gray-200);
      max-width: 350px;
      margin-left: auto;
    }
    .total-row {
      display: flex;
      justify-content: space-between;
      padding: 4px 0;
      font-size: 14px;
    }
    .total-grand {
      font-weight: 700;
      font-size: 16px;
      padding-top: 8px;
      border-top: 1px solid var(--gray-200);
      margin-top: 4px;
    }
  `],
})
export class InvoiceDetailComponent implements OnInit {
  invoice = signal<InvoiceDetail | null>(null);
  loading = signal(true);
  imageError = false;

  private invoiceId = '';

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private invoiceService: InvoiceService,
    private scanService: ScanService
  ) {}

  ngOnInit() {
    this.invoiceId = this.route.snapshot.paramMap.get('id')!;
    this.invoiceService.getById(this.invoiceId).subscribe({
      next: (data) => {
        this.invoice.set(data);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  getImageUrl(): string {
    const scanJobId = this.invoice()?.scanJob?.id;
    return scanJobId ? this.scanService.getImageUrl(scanJobId) : '';
  }

  markVerified() {
    this.invoiceService.update(this.invoiceId, { trangThai: 'Verified' } as any).subscribe({
      next: (updated) => this.invoice.set(updated),
    });
  }
}
