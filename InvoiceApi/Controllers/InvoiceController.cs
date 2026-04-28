using InvoiceApi.Data;
using InvoiceApi.DTOs;
using InvoiceApi.Models;
using InvoiceApi.Services;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Microsoft.EntityFrameworkCore;

namespace InvoiceApi.Controllers;

[ApiController]
[Route("api/[controller]")]
[Authorize]
public class InvoiceController : ControllerBase
{
    private readonly AppDbContext _db;
    private readonly IMessageLocalizer _localizer;

    public InvoiceController(AppDbContext db, IMessageLocalizer localizer)
    {
        _db = db;
        _localizer = localizer;
    }

    /// <summary>
    /// List invoices with filtering, search, and pagination.
    /// </summary>
    [HttpGet]
    public async Task<ActionResult<InvoiceListResponse>> List([FromQuery] InvoiceQueryParams query)
    {
        var q = _db.Invoices.AsQueryable();

        // Filters
        if (query.TrangThai.HasValue)
            q = q.Where(i => i.TrangThai == query.TrangThai.Value);

        if (query.NgayLapFrom.HasValue)
            q = q.Where(i => i.NgayLap >= query.NgayLapFrom.Value);

        if (query.NgayLapTo.HasValue)
            q = q.Where(i => i.NgayLap <= query.NgayLapTo.Value);

        if (!string.IsNullOrEmpty(query.MaSoThue))
            q = q.Where(i => i.NguoiBan_MaSoThue == query.MaSoThue || i.NguoiMua_MaSoThue == query.MaSoThue);

        if (query.NeedsManualCorrection.HasValue)
            q = q.Where(i => i.NeedsManualCorrection == query.NeedsManualCorrection.Value);

        // Free text search across key fields
        if (!string.IsNullOrEmpty(query.Search))
        {
            var search = query.Search.ToLower();
            q = q.Where(i =>
                (i.SoHoaDon != null && i.SoHoaDon.ToLower().Contains(search)) ||
                (i.NguoiBan_Ten != null && i.NguoiBan_Ten.ToLower().Contains(search)) ||
                (i.NguoiBan_MaSoThue != null && i.NguoiBan_MaSoThue.Contains(search)) ||
                (i.NguoiMua_Ten != null && i.NguoiMua_Ten.ToLower().Contains(search)) ||
                (i.NguoiMua_MaSoThue != null && i.NguoiMua_MaSoThue.Contains(search))
            );
        }

        var totalCount = await q.CountAsync();

        // Sorting
        q = query.SortBy?.ToLower() switch
        {
            "ngaylap" => query.SortDesc ? q.OrderByDescending(i => i.NgayLap) : q.OrderBy(i => i.NgayLap),
            "tongtien" => query.SortDesc ? q.OrderByDescending(i => i.TongTienThanhToan) : q.OrderBy(i => i.TongTienThanhToan),
            "sohoadon" => query.SortDesc ? q.OrderByDescending(i => i.SoHoaDon) : q.OrderBy(i => i.SoHoaDon),
            _ => query.SortDesc ? q.OrderByDescending(i => i.CreatedAt) : q.OrderBy(i => i.CreatedAt)
        };

        var items = await q
            .Skip((query.Page - 1) * query.PageSize)
            .Take(query.PageSize)
            .Select(i => new InvoiceSummaryDto
            {
                Id = i.Id,
                SoHoaDon = i.SoHoaDon,
                KyHieuHoaDon = i.KyHieuHoaDon,
                NgayLap = i.NgayLap,
                NguoiBan_Ten = i.NguoiBan_Ten,
                NguoiBan_MaSoThue = i.NguoiBan_MaSoThue,
                NguoiMua_Ten = i.NguoiMua_Ten,
                NguoiMua_MaSoThue = i.NguoiMua_MaSoThue,
                TongTienThanhToan = i.TongTienThanhToan,
                TrangThai = i.TrangThai,
                IsOcrExtracted = i.IsOcrExtracted,
                NeedsManualCorrection = i.NeedsManualCorrection,
                CreatedAt = i.CreatedAt
            })
            .ToListAsync();

        return Ok(new InvoiceListResponse
        {
            TotalCount = totalCount,
            Page = query.Page,
            PageSize = query.PageSize,
            Items = items
        });
    }

    /// <summary>
    /// Get full invoice details including line items and scan job info.
    /// </summary>
    [HttpGet("{id}")]
    public async Task<ActionResult<InvoiceDetailDto>> GetById(Guid id)
    {
        var invoice = await _db.Invoices
            .Include(i => i.ChiTietHangHoa.OrderBy(li => li.STT))
            .Include(i => i.ScanJob)
            .FirstOrDefaultAsync(i => i.Id == id);

        if (invoice == null) return NotFound();

        return Ok(MapToDetailDto(invoice));
    }

    /// <summary>
    /// Update an invoice (manual correction of OCR results).
    /// </summary>
    [HttpPut("{id}")]
    public async Task<ActionResult<InvoiceDetailDto>> Update(Guid id, [FromBody] InvoiceUpdateRequest request)
    {
        var invoice = await _db.Invoices
            .Include(i => i.ChiTietHangHoa)
            .FirstOrDefaultAsync(i => i.Id == id);

        if (invoice == null) return NotFound();

        // Update scalar fields (only if provided)
        if (request.KyHieuHoaDon != null) invoice.KyHieuHoaDon = request.KyHieuHoaDon;
        if (request.SoHoaDon != null) invoice.SoHoaDon = request.SoHoaDon;
        if (request.NgayLap.HasValue) invoice.NgayLap = request.NgayLap;
        if (request.HinhThucThanhToan != null) invoice.HinhThucThanhToan = request.HinhThucThanhToan;

        if (request.NguoiBan_Ten != null) invoice.NguoiBan_Ten = request.NguoiBan_Ten;
        if (request.NguoiBan_MaSoThue != null) invoice.NguoiBan_MaSoThue = request.NguoiBan_MaSoThue;
        if (request.NguoiBan_DiaChi != null) invoice.NguoiBan_DiaChi = request.NguoiBan_DiaChi;

        if (request.NguoiMua_Ten != null) invoice.NguoiMua_Ten = request.NguoiMua_Ten;
        if (request.NguoiMua_MaSoThue != null) invoice.NguoiMua_MaSoThue = request.NguoiMua_MaSoThue;
        if (request.NguoiMua_DiaChi != null) invoice.NguoiMua_DiaChi = request.NguoiMua_DiaChi;
        if (request.NguoiMua_TenNguoiMua != null) invoice.NguoiMua_TenNguoiMua = request.NguoiMua_TenNguoiMua;

        if (request.TongTienChuaThue.HasValue) invoice.TongTienChuaThue = request.TongTienChuaThue;
        if (request.ThueSuat.HasValue) invoice.ThueSuat = request.ThueSuat;
        if (request.TienThueGTGT.HasValue) invoice.TienThueGTGT = request.TienThueGTGT;
        if (request.TongTienThanhToan.HasValue) invoice.TongTienThanhToan = request.TongTienThanhToan;
        if (request.SoTienBangChu != null) invoice.SoTienBangChu = request.SoTienBangChu;

        if (request.TrangThai.HasValue) invoice.TrangThai = request.TrangThai.Value;

        // Update line items if provided (replace strategy)
        if (request.ChiTietHangHoa != null)
        {
            // Remove existing items
            _db.InvoiceLineItems.RemoveRange(invoice.ChiTietHangHoa);

            // Add new items
            foreach (var item in request.ChiTietHangHoa)
            {
                invoice.ChiTietHangHoa.Add(new InvoiceLineItem
                {
                    InvoiceId = invoice.Id,
                    STT = item.STT,
                    TenHangHoa = item.TenHangHoa,
                    DonViTinh = item.DonViTinh,
                    SoLuong = item.SoLuong,
                    DonGia = item.DonGia,
                    ThanhTien = item.ThanhTien,
                    ThueSuat = item.ThueSuat,
                    TienThueGTGT = item.TienThueGTGT
                });
            }
        }

        invoice.UpdatedAt = DateTime.UtcNow;

        // If user manually corrected, clear the flag
        if (invoice.NeedsManualCorrection && request.TrangThai == InvoiceStatus.Verified)
            invoice.NeedsManualCorrection = false;

        await _db.SaveChangesAsync();

        // Re-fetch with includes
        invoice = await _db.Invoices
            .Include(i => i.ChiTietHangHoa.OrderBy(li => li.STT))
            .Include(i => i.ScanJob)
            .FirstAsync(i => i.Id == id);

        return Ok(MapToDetailDto(invoice));
    }

    /// <summary>
    /// Delete an invoice (only Draft or Cancelled).
    /// </summary>
    [HttpDelete("{id}")]
    public async Task<ActionResult> Delete(Guid id)
    {
        var invoice = await _db.Invoices.FindAsync(id);
        if (invoice == null) return NotFound();

        if (invoice.TrangThai != InvoiceStatus.Draft && invoice.TrangThai != InvoiceStatus.Cancelled)
            return BadRequest(new { message = _localizer["invoice.delete_not_allowed"] });

        _db.Invoices.Remove(invoice);
        await _db.SaveChangesAsync();
        return NoContent();
    }

    /// <summary>
    /// Get statistics for the dashboard.
    /// </summary>
    [HttpGet("stats")]
    public async Task<ActionResult> GetStats()
    {
        var stats = new
        {
            TotalInvoices = await _db.Invoices.CountAsync(),
            Draft = await _db.Invoices.CountAsync(i => i.TrangThai == InvoiceStatus.Draft),
            NeedReview = await _db.Invoices.CountAsync(i => i.TrangThai == InvoiceStatus.NeedReview),
            Verified = await _db.Invoices.CountAsync(i => i.TrangThai == InvoiceStatus.Verified),
            Exported = await _db.Invoices.CountAsync(i => i.TrangThai == InvoiceStatus.Exported),
            OcrExtracted = await _db.Invoices.CountAsync(i => i.IsOcrExtracted),
            ManuallyCreated = await _db.Invoices.CountAsync(i => !i.IsOcrExtracted),
            PendingScans = await _db.ScanJobs.CountAsync(s => s.Status == ScanJobStatus.Pending || s.Status == ScanJobStatus.Processing),
            FailedScans = await _db.ScanJobs.CountAsync(s => s.Status == ScanJobStatus.Failed),
            AvgProcessingTimeMs = await _db.ScanJobs
                .Where(s => s.ProcessingTimeMs.HasValue)
                .AverageAsync(s => (double?)s.ProcessingTimeMs) ?? 0
        };

        return Ok(stats);
    }

    private static InvoiceDetailDto MapToDetailDto(Invoice invoice)
    {
        return new InvoiceDetailDto
        {
            Id = invoice.Id,
            ScanJobId = invoice.ScanJobId,
            KyHieuHoaDon = invoice.KyHieuHoaDon,
            SoHoaDon = invoice.SoHoaDon,
            NgayLap = invoice.NgayLap,
            HinhThucThanhToan = invoice.HinhThucThanhToan,
            NguoiBan_Ten = invoice.NguoiBan_Ten,
            NguoiBan_MaSoThue = invoice.NguoiBan_MaSoThue,
            NguoiBan_DiaChi = invoice.NguoiBan_DiaChi,
            NguoiMua_Ten = invoice.NguoiMua_Ten,
            NguoiMua_MaSoThue = invoice.NguoiMua_MaSoThue,
            NguoiMua_DiaChi = invoice.NguoiMua_DiaChi,
            NguoiMua_TenNguoiMua = invoice.NguoiMua_TenNguoiMua,
            TongTienChuaThue = invoice.TongTienChuaThue,
            ThueSuat = invoice.ThueSuat,
            TienThueGTGT = invoice.TienThueGTGT,
            TongTienThanhToan = invoice.TongTienThanhToan,
            SoTienBangChu = invoice.SoTienBangChu,
            TrangThai = invoice.TrangThai,
            IsOcrExtracted = invoice.IsOcrExtracted,
            NeedsManualCorrection = invoice.NeedsManualCorrection,
            CreatedAt = invoice.CreatedAt,
            UpdatedAt = invoice.UpdatedAt,
            ChiTietHangHoa = invoice.ChiTietHangHoa.Select(li => new LineItemDto
            {
                Id = li.Id,
                STT = li.STT,
                TenHangHoa = li.TenHangHoa,
                DonViTinh = li.DonViTinh,
                SoLuong = li.SoLuong,
                DonGia = li.DonGia,
                ThanhTien = li.ThanhTien,
                ThueSuat = li.ThueSuat,
                TienThueGTGT = li.TienThueGTGT
            }).ToList(),
            ScanJob = invoice.ScanJob != null ? new ScanJobInfoDto
            {
                Id = invoice.ScanJob.Id,
                OriginalFileName = invoice.ScanJob.OriginalFileName,
                Status = invoice.ScanJob.Status,
                OcrConfidenceScore = invoice.ScanJob.OcrConfidenceScore,
                ProcessingTimeMs = invoice.ScanJob.ProcessingTimeMs,
                CreatedAt = invoice.ScanJob.CreatedAt
            } : null
        };
    }
}
