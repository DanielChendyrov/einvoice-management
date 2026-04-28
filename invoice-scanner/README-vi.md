# Invoice Scanner - Ứng Dụng Di Động React Native

## Điều kiện tiên quyết

- Node.js 18+
- App Expo Go đã được cài trên điện thoại của bạn (App Store / Google Play)

## Bắt đầu nhanh

```bash
cd invoice-scanner

# Cài các phụ thuộc
npm install

# Cài thêm các package navigation
npx expo install @react-navigation/native @react-navigation/bottom-tabs @react-navigation/native-stack

# Khởi động dev server
npx expo start
```

Quét mã QR bằng Expo Go trên điện thoại của bạn.

## Kết nối tới API

Sửa `src/services/api.ts` và đặt giá trị API_BASE phù hợp:

- **Máy ảo Android:** `http://10.0.2.2:5000/api` (đã đặt sẵn)
- **Máy ảo iOS:** `http://localhost:5000/api`
- **Thiết bị thật:** `http://<ip-may-tinh-cua-ban>:5000/api`

Để tìm IP của máy tính: `ipconfig` (Windows) hoặc `ifconfig` (Mac/Linux).

## Các màn hình

- **Login** - Xác thực bằng tên người dùng/mật khẩu (JWT)
- **Camera** - Chụp ảnh hóa đơn hoặc chọn từ thư viện
- **History** - Danh sách tất cả job quét kèm trạng thái

## Luồng kiểm thử

1. Khởi động backend InvoiceApi: `dotnet run` (trong thư mục InvoiceApi)
2. Khởi động Expo: `npx expo start` (trong thư mục hiện tại)
3. Mở Expo Go trên điện thoại, quét mã QR
4. Đăng nhập bằng admin / Admin@123
5. Chụp ảnh một tài liệu bất kỳ (OCR giả sẽ xử lý nó)
6. Kiểm tra tab History để xem kết quả
7. Kiểm tra dashboard Angular để xem hóa đơn đã được trích xuất
