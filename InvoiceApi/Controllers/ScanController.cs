using System.Security.Claims;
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
public class ScanController : ControllerBase
{
    private readonly AppDbContext _db;
    private readonly ScanProcessingService _processingService;
    private readonly IWebHostEnvironment _env;
    private readonly ILogger<ScanController> _logger;
    private readonly IMessageLocalizer _localizer;

    private static readonly string[] AllowedExtensions = { ".jpg", ".jpeg", ".png", ".pdf", ".bmp", ".tiff" };
    private const long MaxFileSize = 20 * 1024 * 1024; // 20 MB

    public ScanController(
        AppDbContext db,
        ScanProcessingService processingService,
        IWebHostEnvironment env,
        ILogger<ScanController> logger,
        IMessageLocalizer localizer)
    {
        _db = db;
        _processingService = processingService;
        _env = env;
        _logger = logger;
        _localizer = localizer;
    }

    /// <summary>
    /// Upload an invoice image for OCR processing.
    /// Accepts multipart/form-data with a single file field.
    /// </summary>
    [HttpPost("upload")]
    [RequestSizeLimit(MaxFileSize)]
    public async Task<ActionResult> Upload(IFormFile file)
    {
        if (file == null || file.Length == 0)
            return BadRequest(new { message = _localizer["scan.no_file"] });

        var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
        if (!AllowedExtensions.Contains(ext))
            return BadRequest(new { message = _localizer.Format("scan.file_type_not_allowed", ext, string.Join(", ", AllowedExtensions)) });

        if (file.Length > MaxFileSize)
            return BadRequest(new { message = _localizer.Format("scan.file_too_large", MaxFileSize / 1024 / 1024) });

        var userId = Guid.Parse(User.FindFirstValue(ClaimTypes.NameIdentifier)!);

        // Save file to disk
        var uploadsDir = Path.Combine(_env.ContentRootPath, "Uploads", DateTime.UtcNow.ToString("yyyy-MM"));
        Directory.CreateDirectory(uploadsDir);

        var fileName = $"{Guid.NewGuid()}{ext}";
        var filePath = Path.Combine(uploadsDir, fileName);

        await using (var stream = new FileStream(filePath, FileMode.Create))
        {
            await file.CopyToAsync(stream);
        }

        // Create scan job
        var scanJob = new ScanJob
        {
            UserId = userId,
            OriginalFileName = file.FileName,
            ImagePath = filePath,
            Status = ScanJobStatus.Pending
        };

        _db.ScanJobs.Add(scanJob);
        await _db.SaveChangesAsync();

        _logger.LogInformation("ScanJob {ScanJobId} created for file {FileName}", scanJob.Id, file.FileName);

        // Process in background (fire-and-forget for MVP; use Hangfire/queue in production)
        _ = Task.Run(() => _processingService.ProcessScanJobAsync(scanJob.Id));

        return Accepted(new
        {
            scanJobId = scanJob.Id,
            status = scanJob.Status.ToString(),
            message = _localizer["scan.uploaded"]
        });
    }

    /// <summary>
    /// Upload multiple invoice images at once.
    /// </summary>
    [HttpPost("upload-batch")]
    [RequestSizeLimit(MaxFileSize * 10)]
    public async Task<ActionResult> UploadBatch(List<IFormFile> files)
    {
        if (files == null || files.Count == 0)
            return BadRequest(new { message = _localizer["scan.no_files"] });

        var userId = Guid.Parse(User.FindFirstValue(ClaimTypes.NameIdentifier)!);
        var results = new List<object>();

        foreach (var file in files)
        {
            var ext = Path.GetExtension(file.FileName).ToLowerInvariant();
            if (!AllowedExtensions.Contains(ext))
            {
                results.Add(new { fileName = file.FileName, error = _localizer.Format("scan.unsupported_file_type", ext) });
                continue;
            }

            var uploadsDir = Path.Combine(_env.ContentRootPath, "Uploads", DateTime.UtcNow.ToString("yyyy-MM"));
            Directory.CreateDirectory(uploadsDir);

            var fileName = $"{Guid.NewGuid()}{ext}";
            var filePath = Path.Combine(uploadsDir, fileName);

            await using (var stream = new FileStream(filePath, FileMode.Create))
            {
                await file.CopyToAsync(stream);
            }

            var scanJob = new ScanJob
            {
                UserId = userId,
                OriginalFileName = file.FileName,
                ImagePath = filePath,
                Status = ScanJobStatus.Pending
            };

            _db.ScanJobs.Add(scanJob);
            results.Add(new { fileName = file.FileName, scanJobId = scanJob.Id });
        }

        await _db.SaveChangesAsync();

        // Process all jobs
        var jobIds = results
            .Where(r => r.GetType().GetProperty("scanJobId") != null)
            .Select(r => (Guid)r.GetType().GetProperty("scanJobId")!.GetValue(r)!)
            .ToList();

        foreach (var jobId in jobIds)
        {
            _ = Task.Run(() => _processingService.ProcessScanJobAsync(jobId));
        }

        return Accepted(new { results, totalQueued = jobIds.Count });
    }

    /// <summary>
    /// Get the status of a scan job.
    /// </summary>
    [HttpGet("{id}")]
    public async Task<ActionResult> GetScanJob(Guid id)
    {
        var job = await _db.ScanJobs
            .Include(j => j.Invoice)
            .FirstOrDefaultAsync(j => j.Id == id);

        if (job == null) return NotFound();

        return Ok(new
        {
            id = job.Id,
            originalFileName = job.OriginalFileName,
            status = job.Status.ToString(),
            ocrConfidence = job.OcrConfidenceScore,
            errorMessage = job.ErrorMessage,
            processingTimeMs = job.ProcessingTimeMs,
            createdAt = job.CreatedAt,
            completedAt = job.CompletedAt,
            invoiceId = job.Invoice?.Id
        });
    }

    /// <summary>
    /// List all scan jobs for the current user (or all if admin).
    /// </summary>
    [HttpGet]
    public async Task<ActionResult> ListScanJobs(
        [FromQuery] int page = 1,
        [FromQuery] int pageSize = 20,
        [FromQuery] ScanJobStatus? status = null)
    {
        var userId = Guid.Parse(User.FindFirstValue(ClaimTypes.NameIdentifier)!);
        var isAdmin = User.IsInRole(UserRole.Admin.ToString()) || User.IsInRole(UserRole.SuperAdmin.ToString());

        var query = _db.ScanJobs.AsQueryable();

        if (!isAdmin)
            query = query.Where(j => j.UserId == userId);

        if (status.HasValue)
            query = query.Where(j => j.Status == status.Value);

        var totalCount = await query.CountAsync();

        var items = await query
            .OrderByDescending(j => j.CreatedAt)
            .Skip((page - 1) * pageSize)
            .Take(pageSize)
            .Select(j => new
            {
                j.Id,
                j.OriginalFileName,
                Status = j.Status.ToString(),
                j.OcrConfidenceScore,
                j.ProcessingTimeMs,
                j.CreatedAt,
                j.CompletedAt,
                InvoiceId = j.Invoice != null ? j.Invoice.Id : (Guid?)null
            })
            .ToListAsync();

        return Ok(new { totalCount, page, pageSize, items });
    }

    /// <summary>
    /// Get the uploaded image for a scan job (for preview in dashboard).
    /// </summary>
    [HttpGet("{id}/image")]
    public async Task<ActionResult> GetScanJobImage(Guid id)
    {
        var job = await _db.ScanJobs.FindAsync(id);
        if (job == null) return NotFound();

        if (!System.IO.File.Exists(job.ImagePath))
            return NotFound(new { message = _localizer["scan.image_not_found"] });

        var ext = Path.GetExtension(job.ImagePath).ToLowerInvariant();
        var contentType = ext switch
        {
            ".jpg" or ".jpeg" => "image/jpeg",
            ".png" => "image/png",
            ".pdf" => "application/pdf",
            ".bmp" => "image/bmp",
            ".tiff" => "image/tiff",
            _ => "application/octet-stream"
        };

        return PhysicalFile(job.ImagePath, contentType);
    }
}
