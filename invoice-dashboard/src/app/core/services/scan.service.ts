import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { environment } from '@env/environment';
import { ScanJobResponse } from '@core/models/invoice.model';

@Injectable({ providedIn: 'root' })
export class ScanService {
  private url = `${environment.apiUrl}/scan`;

  constructor(private http: HttpClient) {}

  /**
   * Upload a single invoice image for OCR processing.
   */
  upload(file: File) {
    const formData = new FormData();
    formData.append('file', file, file.name);
    return this.http.post<{ scanJobId: string; status: string; message: string }>(
      `${this.url}/upload`,
      formData
    );
  }

  /**
   * Upload multiple invoice images at once.
   */
  uploadBatch(files: File[]) {
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f, f.name));
    return this.http.post<{ results: any[]; totalQueued: number }>(
      `${this.url}/upload-batch`,
      formData
    );
  }

  /**
   * Get the status of a scan job. Poll this until status is Completed or Failed.
   */
  getJob(scanJobId: string) {
    return this.http.get<ScanJobResponse>(`${this.url}/${scanJobId}`);
  }

  /**
   * List all scan jobs.
   */
  listJobs(page = 1, pageSize = 20, status?: string) {
    let params: any = { page, pageSize };
    if (status) params.status = status;
    return this.http.get<{ totalCount: number; items: ScanJobResponse[] }>(this.url, { params });
  }

  /**
   * Get the image URL for a scan job (for preview).
   */
  getImageUrl(scanJobId: string): string {
    return `${this.url}/${scanJobId}/image`;
  }
}
