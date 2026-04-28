import { Component, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { TranslateModule } from '@ngx-translate/core';
import { ScanService } from '@core/services/scan.service';
import { ScanJobResponse } from '@core/models/invoice.model';

@Component({
  selector: 'app-scan-upload',
  standalone: true,
  imports: [RouterLink, TranslateModule],
  template: `
    <div class="page-container">
      <h2 class="mb-4">{{ 'scanUpload.title' | translate }}</h2>

      <!-- Upload area -->
      <div class="card">
        <div
          class="upload-zone"
          [class.drag-over]="isDragOver()"
          (dragover)="onDragOver($event)"
          (dragleave)="isDragOver.set(false)"
          (drop)="onDrop($event)"
          (click)="fileInput.click()"
        >
          <input
            #fileInput
            type="file"
            accept="image/*,.pdf"
            multiple
            style="display: none"
            (change)="onFileSelect($event)"
          />

          @if (uploading()) {
            <div class="upload-icon">{{ 'scanUpload.uploading' | translate }}</div>
            <p>{{ 'scanUpload.uploadingHint' | translate }}</p>
          } @else {
            <div class="upload-icon">+</div>
            <p><strong>{{ 'scanUpload.clickToSelect' | translate }}</strong> {{ 'scanUpload.orDragDrop' | translate }}</p>
            <p class="text-sm text-muted">{{ 'scanUpload.supports' | translate }}</p>
          }
        </div>
      </div>

      <!-- Active scan jobs -->
      @if (jobs().length > 0) {
        <div class="card">
          <h3 style="margin-bottom: 12px">{{ 'scanUpload.queue' | translate }}</h3>
          <table class="data-table">
            <thead>
              <tr>
                <th>{{ 'common.file' | translate }}</th>
                <th>{{ 'common.status' | translate }}</th>
                <th>{{ 'common.confidence' | translate }}</th>
                <th>{{ 'common.time' | translate }}</th>
                <th>{{ 'common.action' | translate }}</th>
              </tr>
            </thead>
            <tbody>
              @for (job of jobs(); track job.id) {
                <tr>
                  <td>{{ job.originalFileName }}</td>
                  <td>
                    <span class="badge" [class]="getJobStatusClass(job.status)">
                      {{ 'status.' + job.status | translate }}
                    </span>
                  </td>
                  <td>
                    @if (job.ocrConfidence) {
                      {{ (job.ocrConfidence * 100).toFixed(0) }}%
                    } @else {
                      ---
                    }
                  </td>
                  <td>
                    @if (job.processingTimeMs) {
                      {{ (job.processingTimeMs / 1000).toFixed(1) }}s
                    } @else {
                      ---
                    }
                  </td>
                  <td>
                    @if (job.invoiceId) {
                      <a [routerLink]="['/invoices', job.invoiceId]" class="btn btn-sm btn-primary">
                        {{ 'scanUpload.viewInvoice' | translate }}
                      </a>
                    } @else if (job.status === 'Failed') {
                      <span class="text-sm text-muted">{{ job.errorMessage }}</span>
                    } @else if (job.status === 'Pending' || job.status === 'Processing') {
                      <span class="text-sm text-muted">{{ 'scanUpload.processing' | translate }}</span>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>
  `,
  styles: [`
    .upload-zone {
      border: 2px dashed var(--gray-300);
      border-radius: var(--radius);
      padding: 48px;
      text-align: center;
      cursor: pointer;
      transition: all 0.2s;
    }
    .upload-zone:hover, .upload-zone.drag-over {
      border-color: var(--primary);
      background: rgba(26, 86, 219, 0.02);
    }
    .upload-icon {
      font-size: 36px;
      color: var(--gray-300);
      margin-bottom: 12px;
    }
  `],
})
export class ScanUploadComponent {
  uploading = signal(false);
  isDragOver = signal(false);
  jobs = signal<ScanJobResponse[]>([]);

  private pollingIntervals: any[] = [];

  constructor(private scanService: ScanService, private router: Router) {}

  onDragOver(event: DragEvent) {
    event.preventDefault();
    this.isDragOver.set(true);
  }

  onDrop(event: DragEvent) {
    event.preventDefault();
    this.isDragOver.set(false);
    const files = event.dataTransfer?.files;
    if (files && files.length > 0) {
      this.uploadFiles(Array.from(files));
    }
  }

  onFileSelect(event: Event) {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files.length > 0) {
      this.uploadFiles(Array.from(input.files));
      input.value = ''; // reset so same file can be selected again
    }
  }

  private uploadFiles(files: File[]) {
    this.uploading.set(true);

    if (files.length === 1) {
      this.scanService.upload(files[0]).subscribe({
        next: (res) => {
          this.uploading.set(false);
          this.startPolling(res.scanJobId);
        },
        error: () => this.uploading.set(false),
      });
    } else {
      this.scanService.uploadBatch(files).subscribe({
        next: (res) => {
          this.uploading.set(false);
          res.results.forEach((r: any) => {
            if (r.scanJobId) this.startPolling(r.scanJobId);
          });
        },
        error: () => this.uploading.set(false),
      });
    }
  }

  /**
   * Poll a scan job every 2 seconds until it's done.
   */
  private startPolling(scanJobId: string) {
    // Add a placeholder job
    this.jobs.update((current) => [
      ...current,
      {
        id: scanJobId,
        originalFileName: '...',
        status: 'Pending',
        ocrConfidence: null,
        errorMessage: null,
        processingTimeMs: null,
        createdAt: new Date().toISOString(),
        completedAt: null,
        invoiceId: null,
      },
    ]);

    const interval = setInterval(() => {
      this.scanService.getJob(scanJobId).subscribe({
        next: (job) => {
          // Update the job in our list
          this.jobs.update((current) =>
            current.map((j) => (j.id === scanJobId ? job : j))
          );

          // Stop polling if done
          if (job.status !== 'Pending' && job.status !== 'Processing') {
            clearInterval(interval);
          }
        },
        error: () => clearInterval(interval),
      });
    }, 2000);

    this.pollingIntervals.push(interval);
  }

  getJobStatusClass(status: string): string {
    const map: Record<string, string> = {
      Pending: 'badge-pending',
      Processing: 'badge-processing',
      Completed: 'badge-completed',
      Failed: 'badge-failed',
      ManualReview: 'badge-need-review',
    };
    return map[status] || 'badge-draft';
  }

  ngOnDestroy() {
    this.pollingIntervals.forEach((i) => clearInterval(i));
  }
}
