# Invoice OCR API - Setup Guide

## Prerequisites

- .NET 8 SDK (<https://dotnet.microsoft.com/download/dotnet/8.0>)

## Quick Start

```bash
cd InvoiceApi

# Restore packages
dotnet restore

# Create initial migration
dotnet ef migrations add InitialCreate

# Run the API
dotnet run
```

The API will start at **<http://localhost:5000>**
Swagger UI at **<http://localhost:5000/swagger>**

## Default Admin Account

- Username: `admin`
- Password: `Admin@123`

## First Steps (test with Swagger UI)

1. Open <http://localhost:5000/swagger>
2. Call `POST /api/auth/login` with `{"username": "admin", "password": "Admin@123"}`
3. Copy the `token` from the response
4. Click "Authorize" button in Swagger, paste: `Bearer <your-token>`
5. Now try `POST /api/scan/upload` with any image file
6. Check the scan job status with `GET /api/scan/{id}`
7. Once completed, find the invoice at `GET /api/invoice`

## Project Structure

```txt
InvoiceApi/
  Controllers/
    AuthController.cs      - Login, register, profile
    ScanController.cs      - Image upload, scan job status
    InvoiceController.cs   - Invoice CRUD, search, stats
  Models/
    User.cs                - User entity
    ScanJob.cs             - OCR processing job
    Invoice.cs             - Invoice (TT78 aligned)
    InvoiceLineItem.cs     - Invoice line items
  Services/
    IOcrService.cs         - OCR service interface
    MockOcrService.cs      - Fake OCR for development
    ScanProcessingService.cs - Orchestrates OCR pipeline
  Data/
    AppDbContext.cs         - EF Core context
  DTOs/
    AuthDtos.cs            - Auth request/response
    InvoiceDtos.cs         - Invoice request/response
```

## Swapping to Real OCR API

When you get the real API from your instructor:

1. Create `Services/RealOcrService.cs` implementing `IOcrService`
2. In `Program.cs`, change:

   ```csharp
   // FROM:
   builder.Services.AddScoped<IOcrService, MockOcrService>();
   // TO:
   builder.Services.AddScoped<IOcrService, RealOcrService>();
   ```

3. That's it. Everything else stays the same.

## EF Core Commands Reference

```bash
# Add a new migration after model changes
dotnet ef migrations add <MigrationName>

# Apply migrations
dotnet ef database update

# Reset database (delete invoiceocr.db and re-run)
```
