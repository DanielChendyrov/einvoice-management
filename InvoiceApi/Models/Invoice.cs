using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace InvoiceApi.Models;

public enum InvoiceStatus
{
    Draft,
    NeedReview,
    Verified,
    Exported,
    Cancelled
}

/// <summary>
/// Hoa don - aligned with TT78 e-invoice format.
/// Field names use Vietnamese terminology matching the official schema.
/// </summary>
public class Invoice
{
    [Key]
    public Guid Id { get; set; } = Guid.NewGuid();

    public Guid? ScanJobId { get; set; }

    // --- Invoice identification ---

    /// <summary>Ky hieu hoa don (e.g., 1C26TAA)</summary>
    [MaxLength(50)]
    public string? KyHieuHoaDon { get; set; }

    /// <summary>So hoa don</summary>
    [MaxLength(50)]
    public string? SoHoaDon { get; set; }

    /// <summary>Ngay lap hoa don</summary>
    public DateTime? NgayLap { get; set; }

    /// <summary>Hinh thuc thanh toan: TM (cash), CK (transfer), TM/CK</summary>
    [MaxLength(20)]
    public string? HinhThucThanhToan { get; set; }

    // --- Nguoi ban (Seller) ---

    [MaxLength(500)]
    public string? NguoiBan_Ten { get; set; }

    [MaxLength(20)]
    public string? NguoiBan_MaSoThue { get; set; }

    [MaxLength(500)]
    public string? NguoiBan_DiaChi { get; set; }

    // --- Nguoi mua (Buyer) ---

    [MaxLength(500)]
    public string? NguoiMua_Ten { get; set; }

    [MaxLength(20)]
    public string? NguoiMua_MaSoThue { get; set; }

    [MaxLength(500)]
    public string? NguoiMua_DiaChi { get; set; }

    [MaxLength(200)]
    public string? NguoiMua_TenNguoiMua { get; set; }

    // --- Totals ---

    /// <summary>Tong tien chua thue</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? TongTienChuaThue { get; set; }

    /// <summary>Thue suat GTGT (%)</summary>
    public double? ThueSuat { get; set; }

    /// <summary>Tien thue GTGT</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? TienThueGTGT { get; set; }

    /// <summary>Tong tien thanh toan (grand total)</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? TongTienThanhToan { get; set; }

    /// <summary>So tien bang chu (amount in Vietnamese words)</summary>
    [MaxLength(500)]
    public string? SoTienBangChu { get; set; }

    // --- Status & metadata ---

    public InvoiceStatus TrangThai { get; set; } = InvoiceStatus.Draft;

    /// <summary>True if this invoice was created via OCR extraction</summary>
    public bool IsOcrExtracted { get; set; }

    /// <summary>Flagged when OCR confidence is below threshold</summary>
    public bool NeedsManualCorrection { get; set; }

    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public DateTime UpdatedAt { get; set; } = DateTime.UtcNow;

    // Navigation
    [ForeignKey(nameof(ScanJobId))]
    public ScanJob? ScanJob { get; set; }

    public ICollection<InvoiceLineItem> ChiTietHangHoa { get; set; } = new List<InvoiceLineItem>();
}
