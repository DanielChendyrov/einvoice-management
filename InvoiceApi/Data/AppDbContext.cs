using Microsoft.EntityFrameworkCore;
using InvoiceApi.Models;

namespace InvoiceApi.Data;

public class AppDbContext : DbContext
{
    public AppDbContext(DbContextOptions<AppDbContext> options) : base(options) { }

    public DbSet<User> Users => Set<User>();
    public DbSet<ScanJob> ScanJobs => Set<ScanJob>();
    public DbSet<Invoice> Invoices => Set<Invoice>();
    public DbSet<InvoiceLineItem> InvoiceLineItems => Set<InvoiceLineItem>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        base.OnModelCreating(modelBuilder);

        // User
        modelBuilder.Entity<User>(e =>
        {
            e.HasIndex(u => u.Username).IsUnique();
            e.HasIndex(u => u.Email).IsUnique();
        });

        // ScanJob -> User
        modelBuilder.Entity<ScanJob>(e =>
        {
            e.HasOne(s => s.User)
             .WithMany(u => u.ScanJobs)
             .HasForeignKey(s => s.UserId)
             .OnDelete(DeleteBehavior.Restrict);

            e.HasIndex(s => s.Status);
            e.HasIndex(s => s.CreatedAt);
        });

        // Invoice -> ScanJob (optional)
        modelBuilder.Entity<Invoice>(e =>
        {
            e.HasOne(i => i.ScanJob)
             .WithOne(s => s.Invoice)
             .HasForeignKey<Invoice>(i => i.ScanJobId)
             .OnDelete(DeleteBehavior.SetNull);

            e.HasIndex(i => i.TrangThai);
            e.HasIndex(i => i.NgayLap);
            e.HasIndex(i => i.NguoiBan_MaSoThue);
            e.HasIndex(i => i.NguoiMua_MaSoThue);
            e.HasIndex(i => i.SoHoaDon);
        });

        // InvoiceLineItem -> Invoice
        modelBuilder.Entity<InvoiceLineItem>(e =>
        {
            e.HasOne(li => li.Invoice)
             .WithMany(i => i.ChiTietHangHoa)
             .HasForeignKey(li => li.InvoiceId)
             .OnDelete(DeleteBehavior.Cascade);

            e.HasIndex(li => li.InvoiceId);
        });

        // Seed a default admin user (password: Admin@123)
        modelBuilder.Entity<User>().HasData(new User
        {
            Id = Guid.Parse("00000000-0000-0000-0000-000000000001"),
            Username = "admin",
            Email = "admin@invoiceocr.local",
            PasswordHash = BCrypt.Net.BCrypt.HashPassword("Admin@123"),
            FullName = "System Administrator",
            Role = UserRole.SuperAdmin,
            IsActive = true,
            CreatedAt = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc),
            UpdatedAt = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc)
        });
    }
}
