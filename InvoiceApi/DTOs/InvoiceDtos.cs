using InvoiceApi.Models;

namespace InvoiceApi.DTOs;

// --- Invoice list/detail responses ---

public class InvoiceListResponse
{
    public int TotalCount { get; set; }
    public int Page { get; set; }
    public int PageSize { get; set; }
    public List<InvoiceSummaryDto> Items { get; set; } = new();
}

public class InvoiceSummaryDto
{
    public Guid Id { get; set; }
    public string? SoHoaDon { get; set; }
    public string? KyHieuHoaDon { get; set; }
    public DateTime? NgayLap { get; set; }
    public string? NguoiBan_Ten { get; set; }
    public string? NguoiBan_MaSoThue { get; set; }
    public string? NguoiMua_Ten { get; set; }
    public string? NguoiMua_MaSoThue { get; set; }
    public decimal? TongTienThanhToan { get; set; }
    public InvoiceStatus TrangThai { get; set; }
    public bool IsOcrExtracted { get; set; }
    public bool NeedsManualCorrection { get; set; }
    public DateTime CreatedAt { get; set; }
}

public class InvoiceDetailDto
{
    public Guid Id { get; set; }
    public Guid? ScanJobId { get; set; }

    public string? KyHieuHoaDon { get; set; }
    public string? SoHoaDon { get; set; }
    public DateTime? NgayLap { get; set; }
    public string? HinhThucThanhToan { get; set; }

    public string? NguoiBan_Ten { get; set; }
    public string? NguoiBan_MaSoThue { get; set; }
    public string? NguoiBan_DiaChi { get; set; }

    public string? NguoiMua_Ten { get; set; }
    public string? NguoiMua_MaSoThue { get; set; }
    public string? NguoiMua_DiaChi { get; set; }
    public string? NguoiMua_TenNguoiMua { get; set; }

    public decimal? TongTienChuaThue { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
    public decimal? TongTienThanhToan { get; set; }
    public string? SoTienBangChu { get; set; }

    public InvoiceStatus TrangThai { get; set; }
    public bool IsOcrExtracted { get; set; }
    public bool NeedsManualCorrection { get; set; }
    public DateTime CreatedAt { get; set; }
    public DateTime UpdatedAt { get; set; }

    public List<LineItemDto> ChiTietHangHoa { get; set; } = new();

    // ScanJob info (if OCR-extracted)
    public ScanJobInfoDto? ScanJob { get; set; }
}

public class LineItemDto
{
    public Guid Id { get; set; }
    public int STT { get; set; }
    public string? TenHangHoa { get; set; }
    public string? DonViTinh { get; set; }
    public decimal? SoLuong { get; set; }
    public decimal? DonGia { get; set; }
    public decimal? ThanhTien { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
}

public class ScanJobInfoDto
{
    public Guid Id { get; set; }
    public string OriginalFileName { get; set; } = string.Empty;
    public ScanJobStatus Status { get; set; }
    public double? OcrConfidenceScore { get; set; }
    public long? ProcessingTimeMs { get; set; }
    public DateTime CreatedAt { get; set; }
}

// --- Update request ---

public class InvoiceUpdateRequest
{
    public string? KyHieuHoaDon { get; set; }
    public string? SoHoaDon { get; set; }
    public DateTime? NgayLap { get; set; }
    public string? HinhThucThanhToan { get; set; }

    public string? NguoiBan_Ten { get; set; }
    public string? NguoiBan_MaSoThue { get; set; }
    public string? NguoiBan_DiaChi { get; set; }

    public string? NguoiMua_Ten { get; set; }
    public string? NguoiMua_MaSoThue { get; set; }
    public string? NguoiMua_DiaChi { get; set; }
    public string? NguoiMua_TenNguoiMua { get; set; }

    public decimal? TongTienChuaThue { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
    public decimal? TongTienThanhToan { get; set; }
    public string? SoTienBangChu { get; set; }

    public InvoiceStatus? TrangThai { get; set; }

    public List<LineItemUpdateDto>? ChiTietHangHoa { get; set; }
}

public class LineItemUpdateDto
{
    public Guid? Id { get; set; }  // null = new item
    public int STT { get; set; }
    public string? TenHangHoa { get; set; }
    public string? DonViTinh { get; set; }
    public decimal? SoLuong { get; set; }
    public decimal? DonGia { get; set; }
    public decimal? ThanhTien { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
}

// --- Query filter ---

public class InvoiceQueryParams
{
    public int Page { get; set; } = 1;
    public int PageSize { get; set; } = 20;
    public string? Search { get; set; }
    public InvoiceStatus? TrangThai { get; set; }
    public DateTime? NgayLapFrom { get; set; }
    public DateTime? NgayLapTo { get; set; }
    public string? MaSoThue { get; set; }
    public bool? NeedsManualCorrection { get; set; }
    public string SortBy { get; set; } = "CreatedAt";
    public bool SortDesc { get; set; } = true;
}
