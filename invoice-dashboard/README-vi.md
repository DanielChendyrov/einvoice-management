# Invoice Dashboard - Ứng Dụng Web Angular

## Điều kiện tiên quyết

- Node.js 18+
- Angular CLI: `npm install -g @angular/cli`

## Bắt đầu nhanh

```bash
cd invoice-dashboard

# Cài các phụ thuộc
npm install

# Khởi động dev server
ng serve
```

Mở **<http://localhost:4200>** trong trình duyệt của bạn.

## Kết nối tới API

Ứng dụng trỏ về `http://localhost:5000/api` theo mặc định. Để đổi, hãy sửa `src/environments/environment.ts`:

```ts
export const environment = {
  production: false,
  apiUrl: 'http://localhost:5000/api', // đổi ở đây nếu cần
};
```

Đảm bảo backend **InvoiceApi** đang chạy trước khi bạn mở dashboard.

## Đăng nhập

- Tên người dùng: `admin`
- Mật khẩu: `Admin@123`

Tất cả route trừ `/login` được bảo vệ bằng auth guard. JWT token sẽ tự động được đính kèm qua một HTTP interceptor.

## Các trang

- **Dashboard** (`/dashboard`) - Thống kê tổng quan và hoạt động gần đây
- **Danh sách hóa đơn** (`/invoices`) - Tìm kiếm và duyệt tất cả hóa đơn đã trích xuất
- **Chi tiết hóa đơn** (`/invoices/:id`) - Xem đầy đủ một hóa đơn
- **Chỉnh sửa hóa đơn** (`/invoices/:id/edit`) - Sửa thủ công kết quả OCR
- **Tải lên để quét** (`/scan`) - Tải ảnh hóa đơn lên để kích hoạt OCR

## Cấu trúc dự án

```txt
src/app/
  core/
    guards/
      auth.guard.ts          - Chuyển hướng người dùng chưa xác thực về /login
    interceptors/
      jwt.interceptor.ts     - Đính kèm Bearer token vào mọi request
    models/
      invoice.model.ts       - Các kiểu dữ liệu cho hóa đơn và dòng chi tiết
    services/
      auth.service.ts        - Đăng nhập, đăng xuất, lưu token
      invoice.service.ts     - Các lời gọi API CRUD cho hóa đơn
      scan.service.ts        - Các lời gọi API cho job quét
  features/
    auth/
      login.component.ts     - Form đăng nhập
    dashboard/
      dashboard.component.ts - Tổng quan thống kê
    invoices/
      invoice-list/          - Bảng hóa đơn có thể tìm kiếm
      invoice-detail/        - Xem hóa đơn ở chế độ chỉ đọc
      invoice-edit/          - Form chỉnh sửa hóa đơn
    scan/
      scan-upload.component.ts - Tải ảnh lên + polling trạng thái job
```

## Luồng kiểm thử

1. Khởi động backend InvoiceApi: `dotnet run` (trong thư mục `InvoiceApi`)
2. Khởi động ứng dụng này: `ng serve` (trong thư mục hiện tại)
3. Mở <http://localhost:4200> và đăng nhập bằng `admin` / `Admin@123`
4. Vào **Scan** và tải lên một ảnh đã chụp từ ứng dụng di động
5. Sau khi xử lý xong, hóa đơn sẽ xuất hiện trong **Invoice List**
6. Mở nó để xem hoặc chỉnh sửa dữ liệu đã trích xuất
