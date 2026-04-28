using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace InvoiceApi.Models;

public enum ScanJobStatus
{
    Pending,
    Processing,
    Completed,
    Failed,
    ManualReview
}

public class ScanJob
{
    [Key]
    public Guid Id { get; set; } = Guid.NewGuid();

    public Guid UserId { get; set; }

    [MaxLength(500)]
    public string OriginalFileName { get; set; } = string.Empty;

    [MaxLength(1000)]
    public string ImagePath { get; set; } = string.Empty;

    [MaxLength(1000)]
    public string? ImagePreviewPath { get; set; }

    public ScanJobStatus Status { get; set; } = ScanJobStatus.Pending;

    /// <summary>
    /// Raw JSON/XML response from the OCR server, stored for debugging and audit
    /// </summary>
    public string? OcrRawResponse { get; set; }

    public double? OcrConfidenceScore { get; set; }

    [MaxLength(2000)]
    public string? ErrorMessage { get; set; }

    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;
    public DateTime? CompletedAt { get; set; }
    public long? ProcessingTimeMs { get; set; }

    // Navigation
    [ForeignKey(nameof(UserId))]
    public User User { get; set; } = null!;

    public Invoice? Invoice { get; set; }
}
