# Invoice OCR — Mã Nguồn

Repository này chứa ba thành phần của một đề tài khóa luận về quét hóa đơn trên thiết bị di động và quản lý hóa đơn điện tử, được sắp xếp theo (ở mức tương đối) schema hóa đơn TT78 của Việt Nam.

| Thư mục | Công nghệ | Vai trò |
| --- | --- | --- |
| `InvoiceApi/` | ASP.NET Core 8 + EF Core + SQLite | REST API backend, xác thực JWT, điều phối pipeline OCR |
| `invoice-scanner/` | React Native 0.85 (Expo SDK 55) + TypeScript | Ứng dụng di động để chụp ảnh hóa đơn và tải lên |
| `invoice-dashboard/` | Angular 21 + TypeScript | Dashboard web để rà soát, tìm kiếm và quản lý hóa đơn |

API là trung tâm: ứng dụng di động tải ảnh lên đó, dashboard đọc/chỉnh sửa hóa đơn từ đó. Hãy chạy API trước; hai client sẽ trỏ về API qua các base URL có thể cấu hình được.

## Tổng quan kiến trúc

```txt
[invoice-scanner (Expo)] ──upload image──▶ [InvoiceApi] ◀──CRUD/search── [invoice-dashboard (Angular)]
                                               │
                                               ├─ SQLite (invoiceocr.db)
                                               └─ IOcrService (Mock today, Real OCR later)
```

## Điều kiện tiên quyết

Cài các thứ sau một lần trước khi đụng tới bất kỳ dự án nào:

- **.NET 8 SDK** — <https://dotnet.microsoft.com/download/dotnet/8.0>
- **Node.js 20.19+ hoặc 22.12+** (yêu cầu của Angular 21) — <https://nodejs.org>
- **Angular CLI** (global): `npm install -g @angular/cli@21`
- **EF Core CLI** (global): `dotnet tool install --global dotnet-ef`
- **Expo Go** trên điện thoại của bạn (App Store / Google Play) nếu muốn kiểm thử app di động trên thiết bị thật

Tùy chọn nhưng hữu ích: Android Studio (cho máy ảo Android) hoặc Xcode (cho máy ảo iOS).

---

## 1. `InvoiceApi` — Backend API

ASP.NET Core 8 Web API với xác thực JWT, EF Core + SQLite, Swagger UI và dịch vụ OCR có thể thay thế.

### Chạy cục bộ (môi trường phát triển)

```bash
cd InvoiceApi

# Khôi phục các NuGet package
dotnet restore

# Áp dụng migrations (cũng tự chạy lúc khởi động, nhưng chạy thủ công thì an toàn hơn)
dotnet ef database update

# Chạy với hot reload
dotnet run
```

API lắng nghe trên **<http://0.0.0.0:5000>** (được cấu hình qua `Kestrel.Endpoints.Http.Url` trong `appsettings.json`). Swagger UI có sẵn tại **<http://localhost:5000/swagger>** chỉ trong môi trường Development.

**Tài khoản admin mặc định** (được seed ở lần chạy đầu tiên):

- Tên người dùng: `admin`
- Mật khẩu: `Admin@123`

### Cấu hình

`appsettings.json` chứa chuỗi kết nối SQLite và cấu hình JWT. Đối với môi trường dev cục bộ, hãy ghi đè qua `appsettings.Development.json`. Các khóa cần lưu ý:

- `ConnectionStrings:DefaultConnection` — đường dẫn tới file SQLite (`invoiceocr.db` mặc định, nằm cạnh file binary)
- `Jwt:Key` / `Jwt:Issuer` / `Jwt:Audience` — cấu hình ký JWT. Thay `Jwt:Key` bằng một secret thật trước khi triển khai ở môi trường không phải cục bộ.
- `Kestrel:Endpoints:Http:Url` — địa chỉ bind; đổi nếu cổng 5000 đã bị chiếm.

### Migrations của EF Core

```bash
# Sau khi sửa model, tạo migration mới
dotnet ef migrations add <MigrationName>

# Áp dụng các migration đang chờ
dotnet ef database update

# Đặt lại DB cục bộ: xóa các file invoiceocr.db* và chạy lại
```

### Thay thế nhà cung cấp OCR

API được bàn giao kèm `MockOcrService` để pipeline có thể chạy end-to-end mà không cần backend OCR thật. Khi đã có API thật:

1. Thêm `Services/RealOcrService.cs` hiện thực `IOcrService`.
2. Trong `Program.cs`, đổi phần đăng ký DI:

   ```csharp
   // Từ:
   builder.Services.AddScoped<IOcrService, MockOcrService>();
   // Sang:
   builder.Services.AddScoped<IOcrService, RealOcrService>();
   ```

### Build cho môi trường production

```bash
# Publish self-contained cho win-x64 (đổi RID nếu cần: linux-x64, osx-arm64, v.v.)
dotnet publish -c Release -r win-x64 --self-contained false -o ./publish

# Publish phụ thuộc framework (nhỏ hơn, cần .NET 8 runtime trên máy đích)
dotnet publish -c Release -o ./publish
```

Trước khi triển khai:

- Đặt `ASPNETCORE_ENVIRONMENT=Production` (việc này tắt Swagger).
- Thay `Jwt:Key` bằng một secret mạnh (biến môi trường `Jwt__Key` ghi đè giá trị JSON).
- Quyết định xem file SQLite nên đặt ở đâu và cập nhật `ConnectionStrings__DefaultConnection` tương ứng. Đối với triển khai đa instance, hãy chuyển sang DB trên server (SQL Server / PostgreSQL) bằng cách thay `UseSqlite` trong `Program.cs`.
- Siết chặt chính sách CORS — `AllowAnyOrigin` trong `Program.cs` chỉ dùng cho dev.

Chạy binary đã publish bằng `dotnet InvoiceApi.dll` (hoặc `./InvoiceApi` nếu publish self-contained).

---

## 2. `invoice-scanner` — Ứng dụng di động (React Native / Expo)

Ứng dụng React Native được quản lý bởi Expo. Xử lý đăng nhập, chụp ảnh từ camera/thư viện, tải lên API và hiển thị lịch sử quét.

### Chạy cục bộ (môi trường phát triển)

```bash
cd invoice-scanner

# Cài các phụ thuộc
npm install

# Khởi động Metro bundler
npx expo start
```

Các tùy chọn từ prompt của Expo CLI:

- Bấm `a` để mở trên máy ảo Android
- Bấm `i` để mở trên máy ảo iOS (chỉ trên macOS)
- Quét mã QR bằng **Expo Go** trên thiết bị thật

### Trỏ về API

Sửa `src/services/api.ts` và đặt `API_BASE` để khớp với nơi mà API có thể truy cập được **từ thiết bị đang chạy app**:

| Thiết bị | `API_BASE` |
| --- | --- |
| Máy ảo Android | `http://10.0.2.2:5000/api` (mặc định) |
| Máy ảo iOS | `http://localhost:5000/api` |
| Điện thoại thật | `http://<ip-lan-cua-may-tinh>:5000/api` (ví dụ `http://192.168.1.42:5000/api`) |

Trên thiết bị thật, điện thoại phải ở cùng mạng Wi-Fi với máy dev, và Windows Firewall phải cho phép lưu lượng đi vào trên cổng 5000. Tìm IP LAN của PC bằng `ipconfig` (Windows) hoặc `ifconfig` / `ip a` (macOS/Linux).

### Build cho môi trường production (Expo EAS)

Lệnh cổ điển `expo build` của Expo đã bị gỡ — hãy dùng EAS Build:

```bash
# Thiết lập một lần
npm install -g eas-cli
eas login
eas build:configure

# Build APK/AAB cho Android
eas build --platform android

# Build IPA cho iOS (cần tài khoản Apple Developer)
eas build --platform ios
```

Trước khi build cho production, hãy thay `API_BASE` đang hardcode trong `src/services/api.ts` bằng một URL production (tốt nhất là sau HTTPS). Một bước vệ sinh code nhanh: trích `API_BASE` ra một `.env` qua `expo-constants` / `app.config.js` để các build dev và prod không bị lẫn URL của nhau.

Cho việc kiểm thử nội bộ mà không cần toàn bộ quy trình lên store, `eas build --profile preview` tạo ra APK / build TestFlight có thể chia sẻ.

---

## 3. `invoice-dashboard` — Dashboard web (Angular 17)

Ứng dụng trang đơn (single-page app) Angular 17 cùng sử dụng API đó.

### Chạy cục bộ (môi trường phát triển)

```bash
cd invoice-dashboard

# Cài các phụ thuộc
npm install

# Khởi động dev server trên http://localhost:4200
npm start           # tương đương `ng serve`
```

Angular CLI sẽ tải lại khi bạn lưu. `src/environments/environment.ts` đã trỏ sẵn về `http://localhost:5000/api`, khớp với mặc định của API ở trên.

### Build cho môi trường production

```bash
# Xuất ra dist/invoice-dashboard/
npm run build       # tương đương `ng build` (cấu hình production là mặc định)
```

Cấu hình `production` trong `angular.json` đổi `src/environments/environment.ts` thành `environment.prod.ts` (file này dùng đường dẫn tương đối `/api`, giả định API được reverse-proxy sau cùng host).

### Triển khai bản build

Thư mục xuất `dist/invoice-dashboard/` là một gói tĩnh. Các cách host:

- **Static host** (Netlify, Vercel, GitHub Pages, Azure Static Web Apps) — thêm rule rewrite để mọi route không xác định đều fallback về `index.html` (cho routing SPA), và cấu hình host/CDN để proxy `/api/*` tới server API (hoặc chuyển `environment.prod.ts` về lại URL API tuyệt đối và bật CORS trên API).
- **Sau nginx / IIS** đặt cùng chỗ với API — phục vụ `dist/invoice-dashboard/` như nội dung tĩnh và reverse-proxy `/api/` tới `http://localhost:5000/`, để cấu hình mặc định `apiUrl: '/api'` trong `environment.prod.ts` chạy được ngay.
- **Docker** — build hai tầng (`node:20` để build, `nginx:alpine` để phục vụ) là pattern thường dùng.

---

## Kiểm thử nhanh end-to-end

Khi cả ba dự án đã chạy cục bộ:

1. Khởi động API: `cd InvoiceApi && dotnet run`
2. Khởi động dashboard: `cd invoice-dashboard && npm start` → mở <http://localhost:4200>
3. Khởi động app di động: `cd invoice-scanner && npx expo start` → mở bằng Expo Go
4. Đăng nhập app di động với `admin` / `Admin@123`
5. Chụp / chọn ảnh của một tài liệu bất kỳ — service OCR giả sẽ sinh ra dữ liệu hóa đơn giả
6. Kiểm tra tab History trên app di động để xem trạng thái job
7. Mở dashboard, đăng nhập bằng cùng thông tin đăng nhập, hóa đơn mới sẽ hiển thị trong danh sách

## Bảng xử lý sự cố nhanh

- **Cổng 5000 đã bị chiếm** — đổi `Kestrel:Endpoints:Http:Url` trong `appsettings.json` và cập nhật base URL của hai client cho khớp.
- **App di động không kết nối được tới API trên thiết bị thật** — gần như luôn là do Windows Firewall hoặc điện thoại ở mạng Wi-Fi khác. Thử `curl http://<ip-may-tinh-cua-ban>:5000/swagger/v1/swagger.json` từ một máy khác trong cùng mạng để xác minh có thể kết nối được.
- **Không tìm thấy `dotnet ef`** — cài global tool: `dotnet tool install --global dotnet-ef`.
- **Phiên bản Angular CLI không khớp** — dự án ghim `^17.3.0`; cài CLI tương ứng: `npm install -g @angular/cli@17`.
- **Expo Go báo "Something went wrong"** — đảm bảo phiên bản Expo Go của bạn hỗ trợ SDK 55 (liệt kê trong `package.json`).
