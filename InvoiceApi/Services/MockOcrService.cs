using System.Text.Json;

namespace InvoiceApi.Services;

/// <summary>
/// Mock OCR service that returns realistic fake data.
/// Use this during development until the real OCR API is available.
///
/// Simulates a ~2 second processing delay to mimic real OCR behavior.
/// Returns randomized but realistic Vietnamese tax invoice data.
/// </summary>
public class MockOcrService : IOcrService
{
    private readonly ILogger<MockOcrService> _logger;
    private static readonly Random _random = new();

    // Sample data pools for realistic variation
    private static readonly string[] SellerNames = new[]
    {
        "CONG TY TNHH THUONG MAI ABC",
        "CONG TY CO PHAN CONG NGHE XYZ",
        "CONG TY TNHH DICH VU KY THUAT DEF",
        "CONG TY TNHH SAN XUAT VA THUONG MAI GHI",
        "CONG TY CO PHAN DAU TU VA PHAT TRIEN MNO"
    };

    private static readonly string[] BuyerNames = new[]
    {
        "CONG TY CO PHAN TAP DOAN VINGROUP",
        "CONG TY TNHH FPT SOFTWARE",
        "CONG TY CO PHAN VIETTEL",
        "CONG TY TNHH SAMSUNG VINA",
        "CONG TY CO PHAN NGAN HANG TECHCOMBANK"
    };

    private static readonly (string Name, string Unit, decimal Price)[] Products = new[]
    {
        ("Dich vu tu van phan mem", "Lan", 5000000m),
        ("Bao tri he thong 03 thang", "Goi", 3000000m),
        ("Giay in A4 (500 to)", "Ram", 85000m),
        ("Muc in HP 85A", "Hop", 350000m),
        ("Dich vu thiet ke website", "Goi", 15000000m),
        ("Laptop Dell Latitude 5540", "Cai", 25000000m),
        ("Man hinh Dell 24 inch", "Cai", 5500000m),
        ("Dich vu hosting 1 nam", "Goi", 2000000m),
        ("Cap mang Cat6 (305m)", "Cuon", 1200000m),
        ("USB Token ky so", "Cai", 800000m),
    };

    public MockOcrService(ILogger<MockOcrService> logger)
    {
        _logger = logger;
    }

    public async Task<OcrResult> ExtractInvoiceAsync(string imagePath, CancellationToken cancellationToken = default)
    {
        _logger.LogInformation("MockOcrService: Processing image {ImagePath}", imagePath);

        // Simulate OCR processing time (1.5 - 3 seconds)
        await Task.Delay(TimeSpan.FromMilliseconds(_random.Next(1500, 3000)), cancellationToken);

        // 10% chance of "failure" to test error handling
        if (_random.NextDouble() < 0.10)
        {
            _logger.LogWarning("MockOcrService: Simulated OCR failure for {ImagePath}", imagePath);
            return new OcrResult
            {
                Success = false,
                Confidence = 0,
                ErrorMessage = "OCR failed: Image quality too low or unrecognized format",
                RawResponse = "{\"status\": \"error\", \"message\": \"Low quality image\"}"
            };
        }

        var data = GenerateRandomInvoice();
        var confidence = 0.70 + _random.NextDouble() * 0.25; // 0.70 - 0.95

        var rawResponse = JsonSerializer.Serialize(data, new JsonSerializerOptions
        {
            WriteIndented = true,
            PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower
        });

        _logger.LogInformation("MockOcrService: Successfully extracted invoice. Confidence: {Confidence:F2}", confidence);

        return new OcrResult
        {
            Success = true,
            Confidence = confidence,
            RawResponse = rawResponse,
            Data = data
        };
    }

    private OcrInvoiceData GenerateRandomInvoice()
    {
        var seller = SellerNames[_random.Next(SellerNames.Length)];
        var buyer = BuyerNames[_random.Next(BuyerNames.Length)];

        // Pick 1-4 random products
        var numItems = _random.Next(1, 5);
        var items = new List<OcrLineItem>();
        decimal totalBeforeVat = 0;

        for (int i = 0; i < numItems; i++)
        {
            var product = Products[_random.Next(Products.Length)];
            var qty = _random.Next(1, 6);
            var amount = product.Price * qty;
            totalBeforeVat += amount;

            items.Add(new OcrLineItem
            {
                STT = i + 1,
                TenHangHoa = product.Name,
                DonViTinh = product.Unit,
                SoLuong = qty,
                DonGia = product.Price,
                ThanhTien = amount
            });
        }

        var vatRate = 10.0;
        var vatAmount = totalBeforeVat * 0.10m;
        var grandTotal = totalBeforeVat + vatAmount;

        return new OcrInvoiceData
        {
            KyHieuHoaDon = $"1C26T{(char)('A' + _random.Next(26))}{(char)('A' + _random.Next(26))}",
            SoHoaDon = _random.Next(1, 10000).ToString("D7"),
            NgayLap = DateTime.Now.AddDays(-_random.Next(0, 90)).ToString("dd/MM/yyyy"),
            HinhThucThanhToan = _random.NextDouble() < 0.6 ? "CK" : "TM/CK",
            NguoiBan = new OcrSellerData
            {
                Ten = seller,
                MaSoThue = _random.NextInt64(1000000000, 9999999999).ToString(),
                DiaChi = $"So {_random.Next(1, 200)} Nguyen Trai, Thanh Xuan, Ha Noi"
            },
            NguoiMua = new OcrBuyerData
            {
                Ten = buyer,
                MaSoThue = _random.NextInt64(1000000000, 9999999999).ToString(),
                DiaChi = $"So {_random.Next(1, 200)} Le Loi, Quan 1, TP Ho Chi Minh",
                TenNguoiMua = "Nguyen Van A"
            },
            ChiTietHangHoa = items,
            TongTienChuaThue = totalBeforeVat,
            ThueSuat = vatRate,
            TienThueGTGT = vatAmount,
            TongTienThanhToan = grandTotal,
            SoTienBangChu = $"{grandTotal:N0} dong" // simplified, real implementation would use proper VN number-to-words
        };
    }
}
