using System.Diagnostics;
using System.Globalization;
using InvoiceApi.Data;
using InvoiceApi.Models;
using Microsoft.EntityFrameworkCore;

namespace InvoiceApi.Services;

/// <summary>
/// Background-ish service that processes a scan job:
/// 1. Sends image to OCR service
/// 2. Maps OCR result to Invoice + LineItems
/// 3. Updates ScanJob status
///
/// In a production system this would be a proper background job (Hangfire, etc.)
/// For the thesis MVP, we call it directly from the controller and let it run.
/// </summary>
public class ScanProcessingService
{
    private readonly AppDbContext _db;
    private readonly IOcrService _ocrService;
    private readonly ILogger<ScanProcessingService> _logger;

    // If OCR confidence is below this threshold, flag for manual review
    private const double ConfidenceThreshold = 0.80;

    public ScanProcessingService(AppDbContext db, IOcrService ocrService, ILogger<ScanProcessingService> logger)
    {
        _db = db;
        _ocrService = ocrService;
        _logger = logger;
    }

    public async Task ProcessScanJobAsync(Guid scanJobId, CancellationToken cancellationToken = default)
    {
        var job = await _db.ScanJobs.FindAsync(new object[] { scanJobId }, cancellationToken);
        if (job == null)
        {
            _logger.LogError("ScanJob {ScanJobId} not found", scanJobId);
            return;
        }

        var stopwatch = Stopwatch.StartNew();
        job.Status = ScanJobStatus.Processing;
        await _db.SaveChangesAsync(cancellationToken);

        try
        {
            var ocrResult = await _ocrService.ExtractInvoiceAsync(job.ImagePath, cancellationToken);

            job.OcrRawResponse = ocrResult.RawResponse;
            job.OcrConfidenceScore = ocrResult.Confidence;

            if (!ocrResult.Success || ocrResult.Data == null)
            {
                job.Status = ScanJobStatus.Failed;
                job.ErrorMessage = ocrResult.ErrorMessage ?? "OCR returned no data";
                _logger.LogWarning("ScanJob {ScanJobId} failed: {Error}", scanJobId, job.ErrorMessage);
            }
            else
            {
                // Map OCR result to Invoice entity
                var invoice = MapOcrToInvoice(ocrResult.Data, ocrResult.Confidence);
                invoice.ScanJobId = job.Id;

                _db.Invoices.Add(invoice);

                job.Status = ocrResult.Confidence < ConfidenceThreshold
                    ? ScanJobStatus.ManualReview
                    : ScanJobStatus.Completed;

                _logger.LogInformation(
                    "ScanJob {ScanJobId} completed. Confidence: {Confidence:F2}, Status: {Status}",
                    scanJobId, ocrResult.Confidence, job.Status);
            }
        }
        catch (Exception ex)
        {
            job.Status = ScanJobStatus.Failed;
            job.ErrorMessage = $"Processing error: {ex.Message}";
            _logger.LogError(ex, "ScanJob {ScanJobId} threw an exception", scanJobId);
        }
        finally
        {
            stopwatch.Stop();
            job.ProcessingTimeMs = stopwatch.ElapsedMilliseconds;
            job.CompletedAt = DateTime.UtcNow;
            await _db.SaveChangesAsync(cancellationToken);
        }
    }

    private Invoice MapOcrToInvoice(OcrInvoiceData data, double confidence)
    {
        var invoice = new Invoice
        {
            KyHieuHoaDon = data.KyHieuHoaDon,
            SoHoaDon = data.SoHoaDon,
            HinhThucThanhToan = data.HinhThucThanhToan,

            NguoiBan_Ten = data.NguoiBan?.Ten,
            NguoiBan_MaSoThue = data.NguoiBan?.MaSoThue,
            NguoiBan_DiaChi = data.NguoiBan?.DiaChi,

            NguoiMua_Ten = data.NguoiMua?.Ten,
            NguoiMua_MaSoThue = data.NguoiMua?.MaSoThue,
            NguoiMua_DiaChi = data.NguoiMua?.DiaChi,
            NguoiMua_TenNguoiMua = data.NguoiMua?.TenNguoiMua,

            TongTienChuaThue = data.TongTienChuaThue,
            ThueSuat = data.ThueSuat,
            TienThueGTGT = data.TienThueGTGT,
            TongTienThanhToan = data.TongTienThanhToan,
            SoTienBangChu = data.SoTienBangChu,

            IsOcrExtracted = true,
            NeedsManualCorrection = confidence < ConfidenceThreshold,
            TrangThai = confidence < ConfidenceThreshold ? InvoiceStatus.NeedReview : InvoiceStatus.Draft,
        };

        // Parse date - OCR may return dd/MM/yyyy format
        if (!string.IsNullOrEmpty(data.NgayLap))
        {
            if (DateTime.TryParseExact(data.NgayLap, new[] { "dd/MM/yyyy", "d/M/yyyy", "yyyy-MM-dd" },
                CultureInfo.InvariantCulture, DateTimeStyles.None, out var parsedDate))
            {
                invoice.NgayLap = parsedDate;
            }
        }

        // Map line items
        foreach (var item in data.ChiTietHangHoa)
        {
            invoice.ChiTietHangHoa.Add(new InvoiceLineItem
            {
                STT = item.STT,
                TenHangHoa = item.TenHangHoa,
                DonViTinh = item.DonViTinh,
                SoLuong = item.SoLuong,
                DonGia = item.DonGia,
                ThanhTien = item.ThanhTien,
            });
        }

        return invoice;
    }
}
