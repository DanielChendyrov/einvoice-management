import { Component, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { TranslateModule, TranslateService } from '@ngx-translate/core';
import { InvoiceService } from '@core/services/invoice.service';
import { InvoiceDetail } from '@core/models/invoice.model';

@Component({
  selector: 'app-invoice-edit',
  standalone: true,
  imports: [FormsModule, RouterLink, TranslateModule],
  template: `
    <div class="page-container">
      @if (invoice()) {
        <div class="flex-between mb-4">
          <div>
            <a [routerLink]="['/invoices', invoice()!.id]" class="text-sm">{{ 'invoiceEdit.backToDetail' | translate }}</a>
            <h2 style="margin-top: 4px">{{ 'invoiceEdit.heading' | translate:{ number: invoice()!.soHoaDon } }}</h2>
          </div>
          <div class="flex gap-2">
            <button class="btn btn-secondary" (click)="cancel()">{{ 'common.cancel' | translate }}</button>
            <button class="btn btn-primary" (click)="save()" [disabled]="saving()">
              {{ (saving() ? 'common.saving' : 'common.saveChanges') | translate }}
            </button>
          </div>
        </div>

        @if (error()) {
          <div class="alert alert-error">{{ error() }}</div>
        }
        @if (saved()) {
          <div class="alert alert-success">{{ 'invoiceEdit.savedSuccess' | translate }}</div>
        }

        <!-- General info -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceEdit.sections.general' | translate }}</h3>
          <div class="form-row">
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.kyHieu' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.kyHieuHoaDon" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.soHoaDon' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.soHoaDon" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.ngayLap' | translate }}</label>
              <input class="form-control" type="date" [(ngModel)]="form.ngayLap" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.paymentMethod' | translate }}</label>
              <select class="form-control" [(ngModel)]="form.hinhThucThanhToan">
                <option value="TM">{{ 'invoiceEdit.paymentOptions.tm' | translate }}</option>
                <option value="CK">{{ 'invoiceEdit.paymentOptions.ck' | translate }}</option>
                <option value="TM/CK">{{ 'invoiceEdit.paymentOptions.tmCk' | translate }}</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Seller -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceEdit.sections.seller' | translate }}</h3>
          <div class="form-row">
            <div class="form-group" style="flex: 2">
              <label>{{ 'invoiceEdit.fields.companyName' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.nguoiBan_Ten" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.taxCode' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.nguoiBan_MaSoThue" />
            </div>
          </div>
          <div class="form-group">
            <label>{{ 'invoiceEdit.fields.address' | translate }}</label>
            <input class="form-control" [(ngModel)]="form.nguoiBan_DiaChi" />
          </div>
        </div>

        <!-- Buyer -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceEdit.sections.buyer' | translate }}</h3>
          <div class="form-row">
            <div class="form-group" style="flex: 2">
              <label>{{ 'invoiceEdit.fields.companyName' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.nguoiMua_Ten" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.taxCode' | translate }}</label>
              <input class="form-control" [(ngModel)]="form.nguoiMua_MaSoThue" />
            </div>
          </div>
          <div class="form-group">
            <label>{{ 'invoiceEdit.fields.address' | translate }}</label>
            <input class="form-control" [(ngModel)]="form.nguoiMua_DiaChi" />
          </div>
        </div>

        <!-- Totals -->
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'invoiceEdit.sections.totals' | translate }}</h3>
          <div class="form-row">
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.subtotal' | translate }}</label>
              <input class="form-control" type="number" [(ngModel)]="form.tongTienChuaThue" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.vatRate' | translate }}</label>
              <input class="form-control" type="number" [(ngModel)]="form.thueSuat" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.vatAmount' | translate }}</label>
              <input class="form-control" type="number" [(ngModel)]="form.tienThueGTGT" />
            </div>
            <div class="form-group">
              <label>{{ 'invoiceEdit.fields.grandTotal' | translate }}</label>
              <input class="form-control" type="number" [(ngModel)]="form.tongTienThanhToan" />
            </div>
          </div>
        </div>
      } @else {
        <p class="text-muted">{{ 'common.loading' | translate }}</p>
      }
    </div>
  `,
  styles: [`
    .form-row {
      display: flex;
      gap: 16px;
    }
    .form-row .form-group {
      flex: 1;
    }
  `],
})
export class InvoiceEditComponent implements OnInit {
  invoice = signal<InvoiceDetail | null>(null);
  saving = signal(false);
  saved = signal(false);
  error = signal('');

  form: any = {};
  private invoiceId = '';

  constructor(
    private route: ActivatedRoute,
    private router: Router,
    private invoiceService: InvoiceService,
    private translate: TranslateService
  ) {}

  ngOnInit() {
    this.invoiceId = this.route.snapshot.paramMap.get('id')!;
    this.invoiceService.getById(this.invoiceId).subscribe({
      next: (data) => {
        this.invoice.set(data);
        // Populate form with current values
        this.form = {
          kyHieuHoaDon: data.kyHieuHoaDon,
          soHoaDon: data.soHoaDon,
          ngayLap: data.ngayLap ? data.ngayLap.split('T')[0] : '',
          hinhThucThanhToan: data.hinhThucThanhToan || 'CK',
          nguoiBan_Ten: data.nguoiBan_Ten,
          nguoiBan_MaSoThue: data.nguoiBan_MaSoThue,
          nguoiBan_DiaChi: data.nguoiBan_DiaChi,
          nguoiMua_Ten: data.nguoiMua_Ten,
          nguoiMua_MaSoThue: data.nguoiMua_MaSoThue,
          nguoiMua_DiaChi: data.nguoiMua_DiaChi,
          tongTienChuaThue: data.tongTienChuaThue,
          thueSuat: data.thueSuat,
          tienThueGTGT: data.tienThueGTGT,
          tongTienThanhToan: data.tongTienThanhToan,
        };
      },
    });
  }

  save() {
    this.saving.set(true);
    this.saved.set(false);
    this.error.set('');

    this.invoiceService.update(this.invoiceId, this.form).subscribe({
      next: (updated) => {
        this.invoice.set(updated);
        this.saving.set(false);
        this.saved.set(true);
        setTimeout(() => this.saved.set(false), 3000);
      },
      error: (err) => {
        this.saving.set(false);
        const fallback = this.translate.instant('invoiceEdit.errorGeneric');
        this.error.set(err.error?.message || fallback);
      },
    });
  }

  cancel() {
    this.router.navigate(['/invoices', this.invoiceId]);
  }
}
