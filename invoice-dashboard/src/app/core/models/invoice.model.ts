// Mirrors the backend DTOs exactly

export type InvoiceStatus = 'Draft' | 'NeedReview' | 'Verified' | 'Exported' | 'Cancelled';
export type ScanJobStatus = 'Pending' | 'Processing' | 'Completed' | 'Failed' | 'ManualReview';

export interface AuthResponse {
  token: string;
  expiresAt: string;
  user: UserInfo;
}

export interface UserInfo {
  id: string;
  username: string;
  email: string;
  fullName: string;
  role: string;
}

export interface InvoiceListResponse {
  totalCount: number;
  page: number;
  pageSize: number;
  items: InvoiceSummary[];
}

export interface InvoiceSummary {
  id: string;
  soHoaDon: string | null;
  kyHieuHoaDon: string | null;
  ngayLap: string | null;
  nguoiBan_Ten: string | null;
  nguoiBan_MaSoThue: string | null;
  nguoiMua_Ten: string | null;
  nguoiMua_MaSoThue: string | null;
  tongTienThanhToan: number | null;
  trangThai: InvoiceStatus;
  isOcrExtracted: boolean;
  needsManualCorrection: boolean;
  createdAt: string;
}

export interface InvoiceDetail {
  id: string;
  scanJobId: string | null;
  kyHieuHoaDon: string | null;
  soHoaDon: string | null;
  ngayLap: string | null;
  hinhThucThanhToan: string | null;

  nguoiBan_Ten: string | null;
  nguoiBan_MaSoThue: string | null;
  nguoiBan_DiaChi: string | null;

  nguoiMua_Ten: string | null;
  nguoiMua_MaSoThue: string | null;
  nguoiMua_DiaChi: string | null;
  nguoiMua_TenNguoiMua: string | null;

  tongTienChuaThue: number | null;
  thueSuat: number | null;
  tienThueGTGT: number | null;
  tongTienThanhToan: number | null;
  soTienBangChu: string | null;

  trangThai: InvoiceStatus;
  isOcrExtracted: boolean;
  needsManualCorrection: boolean;
  createdAt: string;
  updatedAt: string;

  chiTietHangHoa: LineItem[];
  scanJob: ScanJobInfo | null;
}

export interface LineItem {
  id: string;
  stt: number;
  tenHangHoa: string | null;
  donViTinh: string | null;
  soLuong: number | null;
  donGia: number | null;
  thanhTien: number | null;
  thueSuat: number | null;
  tienThueGTGT: number | null;
}

export interface ScanJobInfo {
  id: string;
  originalFileName: string;
  status: ScanJobStatus;
  ocrConfidenceScore: number | null;
  processingTimeMs: number | null;
  createdAt: string;
}

export interface ScanJobResponse {
  id: string;
  originalFileName: string;
  status: string;
  ocrConfidence: number | null;
  errorMessage: string | null;
  processingTimeMs: number | null;
  createdAt: string;
  completedAt: string | null;
  invoiceId: string | null;
}

export interface DashboardStats {
  totalInvoices: number;
  draft: number;
  needReview: number;
  verified: number;
  exported: number;
  ocrExtracted: number;
  manuallyCreated: number;
  pendingScans: number;
  failedScans: number;
  avgProcessingTimeMs: number;
}

export interface InvoiceQueryParams {
  page?: number;
  pageSize?: number;
  search?: string;
  trangThai?: InvoiceStatus;
  ngayLapFrom?: string;
  ngayLapTo?: string;
  maSoThue?: string;
  needsManualCorrection?: boolean;
  sortBy?: string;
  sortDesc?: boolean;
}
