using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace InvoiceApi.Models;

/// <summary>
/// Chi tiet hang hoa, dich vu - individual line items on an invoice.
/// </summary>
public class InvoiceLineItem
{
    [Key]
    public Guid Id { get; set; } = Guid.NewGuid();

    public Guid InvoiceId { get; set; }

    /// <summary>So thu tu (line number)</summary>
    public int STT { get; set; }

    /// <summary>Ten hang hoa / dich vu</summary>
    [MaxLength(500)]
    public string? TenHangHoa { get; set; }

    /// <summary>Don vi tinh (unit of measure)</summary>
    [MaxLength(50)]
    public string? DonViTinh { get; set; }

    /// <summary>So luong</summary>
    [Column(TypeName = "decimal(18,4)")]
    public decimal? SoLuong { get; set; }

    /// <summary>Don gia (unit price)</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? DonGia { get; set; }

    /// <summary>Thanh tien = SoLuong * DonGia</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? ThanhTien { get; set; }

    /// <summary>Thue suat for this line item (%)</summary>
    public double? ThueSuat { get; set; }

    /// <summary>Tien thue GTGT for this line item</summary>
    [Column(TypeName = "decimal(18,2)")]
    public decimal? TienThueGTGT { get; set; }

    // Navigation
    [ForeignKey(nameof(InvoiceId))]
    public Invoice Invoice { get; set; } = null!;
}
