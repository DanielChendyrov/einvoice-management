using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace InvoiceApi.Migrations
{
    /// <inheritdoc />
    public partial class InitialCreate : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "Users",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    Username = table.Column<string>(type: "TEXT", maxLength: 100, nullable: false),
                    Email = table.Column<string>(type: "TEXT", maxLength: 200, nullable: false),
                    PasswordHash = table.Column<string>(type: "TEXT", nullable: false),
                    FullName = table.Column<string>(type: "TEXT", maxLength: 200, nullable: false),
                    Role = table.Column<int>(type: "INTEGER", nullable: false),
                    IsActive = table.Column<bool>(type: "INTEGER", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    UpdatedAt = table.Column<DateTime>(type: "TEXT", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Users", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "ScanJobs",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    UserId = table.Column<Guid>(type: "TEXT", nullable: false),
                    OriginalFileName = table.Column<string>(type: "TEXT", maxLength: 500, nullable: false),
                    ImagePath = table.Column<string>(type: "TEXT", maxLength: 1000, nullable: false),
                    ImagePreviewPath = table.Column<string>(type: "TEXT", maxLength: 1000, nullable: true),
                    Status = table.Column<int>(type: "INTEGER", nullable: false),
                    OcrRawResponse = table.Column<string>(type: "TEXT", nullable: true),
                    OcrConfidenceScore = table.Column<double>(type: "REAL", nullable: true),
                    ErrorMessage = table.Column<string>(type: "TEXT", maxLength: 2000, nullable: true),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    CompletedAt = table.Column<DateTime>(type: "TEXT", nullable: true),
                    ProcessingTimeMs = table.Column<long>(type: "INTEGER", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ScanJobs", x => x.Id);
                    table.ForeignKey(
                        name: "FK_ScanJobs_Users_UserId",
                        column: x => x.UserId,
                        principalTable: "Users",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Restrict);
                });

            migrationBuilder.CreateTable(
                name: "Invoices",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    ScanJobId = table.Column<Guid>(type: "TEXT", nullable: true),
                    KyHieuHoaDon = table.Column<string>(type: "TEXT", maxLength: 50, nullable: true),
                    SoHoaDon = table.Column<string>(type: "TEXT", maxLength: 50, nullable: true),
                    NgayLap = table.Column<DateTime>(type: "TEXT", nullable: true),
                    HinhThucThanhToan = table.Column<string>(type: "TEXT", maxLength: 20, nullable: true),
                    NguoiBan_Ten = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    NguoiBan_MaSoThue = table.Column<string>(type: "TEXT", maxLength: 20, nullable: true),
                    NguoiBan_DiaChi = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    NguoiMua_Ten = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    NguoiMua_MaSoThue = table.Column<string>(type: "TEXT", maxLength: 20, nullable: true),
                    NguoiMua_DiaChi = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    NguoiMua_TenNguoiMua = table.Column<string>(type: "TEXT", maxLength: 200, nullable: true),
                    TongTienChuaThue = table.Column<decimal>(type: "decimal(18,2)", nullable: true),
                    ThueSuat = table.Column<double>(type: "REAL", nullable: true),
                    TienThueGTGT = table.Column<decimal>(type: "decimal(18,2)", nullable: true),
                    TongTienThanhToan = table.Column<decimal>(type: "decimal(18,2)", nullable: true),
                    SoTienBangChu = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    TrangThai = table.Column<int>(type: "INTEGER", nullable: false),
                    IsOcrExtracted = table.Column<bool>(type: "INTEGER", nullable: false),
                    NeedsManualCorrection = table.Column<bool>(type: "INTEGER", nullable: false),
                    CreatedAt = table.Column<DateTime>(type: "TEXT", nullable: false),
                    UpdatedAt = table.Column<DateTime>(type: "TEXT", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_Invoices", x => x.Id);
                    table.ForeignKey(
                        name: "FK_Invoices_ScanJobs_ScanJobId",
                        column: x => x.ScanJobId,
                        principalTable: "ScanJobs",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.SetNull);
                });

            migrationBuilder.CreateTable(
                name: "InvoiceLineItems",
                columns: table => new
                {
                    Id = table.Column<Guid>(type: "TEXT", nullable: false),
                    InvoiceId = table.Column<Guid>(type: "TEXT", nullable: false),
                    STT = table.Column<int>(type: "INTEGER", nullable: false),
                    TenHangHoa = table.Column<string>(type: "TEXT", maxLength: 500, nullable: true),
                    DonViTinh = table.Column<string>(type: "TEXT", maxLength: 50, nullable: true),
                    SoLuong = table.Column<decimal>(type: "decimal(18,4)", nullable: true),
                    DonGia = table.Column<decimal>(type: "decimal(18,2)", nullable: true),
                    ThanhTien = table.Column<decimal>(type: "decimal(18,2)", nullable: true),
                    ThueSuat = table.Column<double>(type: "REAL", nullable: true),
                    TienThueGTGT = table.Column<decimal>(type: "decimal(18,2)", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_InvoiceLineItems", x => x.Id);
                    table.ForeignKey(
                        name: "FK_InvoiceLineItems_Invoices_InvoiceId",
                        column: x => x.InvoiceId,
                        principalTable: "Invoices",
                        principalColumn: "Id",
                        onDelete: ReferentialAction.Cascade);
                });

            migrationBuilder.InsertData(
                table: "Users",
                columns: new[] { "Id", "CreatedAt", "Email", "FullName", "IsActive", "PasswordHash", "Role", "UpdatedAt", "Username" },
                values: new object[] { new Guid("00000000-0000-0000-0000-000000000001"), new DateTime(2026, 1, 1, 0, 0, 0, 0, DateTimeKind.Utc), "admin@invoiceocr.local", "System Administrator", true, "$2a$11$i1YNIkwJKMAkErbv8KAkjOFMXi30auy.K.cPxAJSREZQEXwrqvKIu", 2, new DateTime(2026, 1, 1, 0, 0, 0, 0, DateTimeKind.Utc), "admin" });

            migrationBuilder.CreateIndex(
                name: "IX_InvoiceLineItems_InvoiceId",
                table: "InvoiceLineItems",
                column: "InvoiceId");

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_NgayLap",
                table: "Invoices",
                column: "NgayLap");

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_NguoiBan_MaSoThue",
                table: "Invoices",
                column: "NguoiBan_MaSoThue");

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_NguoiMua_MaSoThue",
                table: "Invoices",
                column: "NguoiMua_MaSoThue");

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_ScanJobId",
                table: "Invoices",
                column: "ScanJobId",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_SoHoaDon",
                table: "Invoices",
                column: "SoHoaDon");

            migrationBuilder.CreateIndex(
                name: "IX_Invoices_TrangThai",
                table: "Invoices",
                column: "TrangThai");

            migrationBuilder.CreateIndex(
                name: "IX_ScanJobs_CreatedAt",
                table: "ScanJobs",
                column: "CreatedAt");

            migrationBuilder.CreateIndex(
                name: "IX_ScanJobs_Status",
                table: "ScanJobs",
                column: "Status");

            migrationBuilder.CreateIndex(
                name: "IX_ScanJobs_UserId",
                table: "ScanJobs",
                column: "UserId");

            migrationBuilder.CreateIndex(
                name: "IX_Users_Email",
                table: "Users",
                column: "Email",
                unique: true);

            migrationBuilder.CreateIndex(
                name: "IX_Users_Username",
                table: "Users",
                column: "Username",
                unique: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "InvoiceLineItems");

            migrationBuilder.DropTable(
                name: "Invoices");

            migrationBuilder.DropTable(
                name: "ScanJobs");

            migrationBuilder.DropTable(
                name: "Users");
        }
    }
}
