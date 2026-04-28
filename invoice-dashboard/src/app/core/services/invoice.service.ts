import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { environment } from '@env/environment';
import {
  InvoiceListResponse,
  InvoiceDetail,
  InvoiceQueryParams,
  DashboardStats,
} from '@core/models/invoice.model';

@Injectable({ providedIn: 'root' })
export class InvoiceService {
  private url = `${environment.apiUrl}/invoice`;

  constructor(private http: HttpClient) {}

  list(query: InvoiceQueryParams = {}) {
    let params = new HttpParams();

    if (query.page) params = params.set('page', query.page);
    if (query.pageSize) params = params.set('pageSize', query.pageSize);
    if (query.search) params = params.set('search', query.search);
    if (query.trangThai) params = params.set('trangThai', query.trangThai);
    if (query.ngayLapFrom) params = params.set('ngayLapFrom', query.ngayLapFrom);
    if (query.ngayLapTo) params = params.set('ngayLapTo', query.ngayLapTo);
    if (query.maSoThue) params = params.set('maSoThue', query.maSoThue);
    if (query.needsManualCorrection !== undefined)
      params = params.set('needsManualCorrection', query.needsManualCorrection);
    if (query.sortBy) params = params.set('sortBy', query.sortBy);
    if (query.sortDesc !== undefined) params = params.set('sortDesc', query.sortDesc);

    return this.http.get<InvoiceListResponse>(this.url, { params });
  }

  getById(id: string) {
    return this.http.get<InvoiceDetail>(`${this.url}/${id}`);
  }

  update(id: string, data: Partial<InvoiceDetail>) {
    return this.http.put<InvoiceDetail>(`${this.url}/${id}`, data);
  }

  delete(id: string) {
    return this.http.delete(`${this.url}/${id}`);
  }

  getStats() {
    return this.http.get<DashboardStats>(`${this.url}/stats`);
  }
}
