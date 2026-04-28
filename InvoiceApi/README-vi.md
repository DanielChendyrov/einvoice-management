# Invoice OCR API - Hướng Dẫn Cài Đặt

## Điều kiện tiên quyết

- .NET 8 SDK (<https://dotnet.microsoft.com/download/dotnet/8.0>)

## Bắt đầu nhanh

```bash
cd InvoiceApi

# Khôi phục các package
dotnet restore

# Tạo migration ban đầu
dotnet ef migrations add InitialCreate

# Chạy API
dotnet run
```

API sẽ khởi chạy tại **<http://localhost:5000>**
Swagger UI tại **<http://localhost:5000/swagger>**

## Tài khoản admin mặc định

- Tên người dùng: `admin`
- Mật khẩu: `Admin@123`

## Các bước đầu tiên (kiểm thử bằng Swagger UI)

1. Mở <http://localhost:5000/swagger>
2. Gọi `POST /api/auth/login` với `{"username": "admin", "password": "Admin@123"}`
3. Sao chép `token` từ phản hồi
4. Nhấn nút "Authorize" trong Swagger, dán: `Bearer <your-token>`
5. Bây giờ thử `POST /api/scan/upload` với bất kỳ file ảnh nào
6. Kiểm tra trạng thái job quét với `GET /api/scan/{id}`
7. Khi đã hoàn tất, tìm hóa đơn tại `GET /api/invoice`

## Cấu trúc dự án

```txt
InvoiceApi/
  Controllers/
    AuthController.cs      - Đăng nhập, đăng ký, hồ sơ cá nhân
    ScanController.cs      - Tải ảnh lên, trạng thái job quét
    InvoiceController.cs   - CRUD hóa đơn, tìm kiếm, thống kê
  Models/
    User.cs                - Thực thể người dùng
    ScanJob.cs             - Job xử lý OCR
    Invoice.cs             - Hóa đơn (theo TT78)
    InvoiceLineItem.cs     - Các dòng chi tiết của hóa đơn
  Services/
    IOcrService.cs         - Giao diện dịch vụ OCR
    MockOcrService.cs      - OCR giả cho môi trường phát triển
    ScanProcessingService.cs - Điều phối pipeline OCR
  Data/
    AppDbContext.cs         - Context của EF Core
  DTOs/
    AuthDtos.cs            - Request/response cho xác thực
    InvoiceDtos.cs         - Request/response cho hóa đơn
```

## Chuyển sang API OCR thật

Khi bạn đã có API thật từ giảng viên:

1. Tạo `Services/RealOcrService.cs` hiện thực `IOcrService`
2. Trong `Program.cs`, đổi:

   ```csharp
   // TỪ:
   builder.Services.AddScoped<IOcrService, MockOcrService>();
   // SANG:
   builder.Services.AddScoped<IOcrService, RealOcrService>();
   ```

3. Chỉ vậy thôi. Mọi thứ khác giữ nguyên.

## Tham chiếu nhanh các lệnh EF Core

```bash
# Thêm migration mới sau khi sửa model
dotnet ef migrations add <MigrationName>

# Áp dụng các migration
dotnet ef database update

# Đặt lại cơ sở dữ liệu (xóa invoiceocr.db và chạy lại)
```
