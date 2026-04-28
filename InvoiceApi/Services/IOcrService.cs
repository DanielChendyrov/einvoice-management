namespace InvoiceApi.Services;

/// <summary>
/// Abstraction for the OCR scanning service.
/// Swap between MockOcrService (development) and RealOcrService (when API is available).
/// </summary>
public interface IOcrService
{
    /// <summary>
    /// Send an invoice image to the OCR server and get extracted data back.
    /// </summary>
    /// <param name="imagePath">Path to the image file on disk</param>
    /// <param name="cancellationToken">Cancellation token</param>
    /// <returns>Parsed OCR result</returns>
    Task<OcrResult> ExtractInvoiceAsync(string imagePath, CancellationToken cancellationToken = default);
}

public class OcrResult
{
    public bool Success { get; set; }
    public double Confidence { get; set; }
    public string? ErrorMessage { get; set; }
    public string? RawResponse { get; set; }
    public OcrInvoiceData? Data { get; set; }
}

public class OcrInvoiceData
{
    public string? KyHieuHoaDon { get; set; }
    public string? SoHoaDon { get; set; }
    public string? NgayLap { get; set; }  // raw string from OCR, parse in service
    public string? HinhThucThanhToan { get; set; }

    public OcrPartyData? NguoiBan { get; set; }
    public OcrPartyData? NguoiMua { get; set; }

    public List<OcrLineItem> ChiTietHangHoa { get; set; } = new();

    public decimal? TongTienChuaThue { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
    public decimal? TongTienThanhToan { get; set; }
    public string? SoTienBangChu { get; set; }
}

public class OcrPartyData
{
    public string? Ten { get; set; }
    public string? MaSoThue { get; set; }
    public string? DiaChi { get; set; }
    public string? TenNguoiMua { get; set; }
}

public class OcrLineItem
{
    public int STT { get; set; }
    public string? TenHangHoa { get; set; }
    public string? DonViTinh { get; set; }
    public decimal? SoLuong { get; set; }
    public decimal? DonGia { get; set; }
    public decimal? ThanhTien { get; set; }
}
