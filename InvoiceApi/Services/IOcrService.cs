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

    public OcrSellerData? NguoiBan { get; set; }
    public OcrBuyerData? NguoiMua { get; set; }

    public List<OcrLineItem> ChiTietHangHoa { get; set; } = new();

    public decimal? TongTienChuaThue { get; set; }
    public double? ThueSuat { get; set; }
    public decimal? TienThueGTGT { get; set; }
    public decimal? TongTienThanhToan { get; set; }
    public string? SoTienBangChu { get; set; }
}

/// <summary>
/// Người bán (seller). Distinct from OcrBuyerData because TT78 invoices
/// never record an individual seller-side name — only the company.
/// </summary>
public class OcrSellerData
{
    public string? Ten { get; set; }
    public string? MaSoThue { get; set; }
    public string? DiaChi { get; set; }
}

/// <summary>
/// Người mua (buyer). Includes TenNguoiMua (Họ tên người mua hàng) — the
/// individual person whose name appears alongside the buyer organization.
/// </summary>
public class OcrBuyerData
{
    public string? Ten { get; set; }
    public string? MaSoThue { get; set; }
    public string? DiaChi { get; set; }
    public string? TenNguoiMua { get; set; }
}

/// <summary>
/// DEPRECATED — use OcrSellerData or OcrBuyerData directly. Kept as a
/// type alias-by-inheritance so older serialized payloads carrying a
/// "TenNguoiMua" field on the seller side still deserialize without
/// throwing. New code should target the explicit Seller/Buyer types.
/// </summary>
public class OcrPartyData : OcrBuyerData { }

public class OcrLineItem
{
    public int STT { get; set; }
    public string? TenHangHoa { get; set; }
    public string? DonViTinh { get; set; }
    public decimal? SoLuong { get; set; }
    public decimal? DonGia { get; set; }
    public decimal? ThanhTien { get; set; }
}
