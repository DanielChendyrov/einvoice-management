# Invoice OCR — Codebase

This repository contains the three components of a thesis project on mobile invoice scanning and e-invoice (hóa đơn điện tử) management, aligned loosely with the Vietnamese TT78 invoice schema.

| Folder | Stack | Role |
| --- | --- | --- |
| `InvoiceApi/` | ASP.NET Core 8 + EF Core + SQLite | Backend REST API, JWT auth, OCR pipeline orchestration |
| `invoice-scanner/` | React Native 0.85 (Expo SDK 55) + TypeScript | Mobile app for capturing invoice photos and uploading them |
| `invoice-dashboard/` | Angular 21 + TypeScript | Web dashboard for reviewing, searching, and managing invoices |

The API is the hub: the mobile app uploads images to it, the dashboard reads/edits invoices from it. Run the API first; the two clients point at it via configurable base URLs.

## Architecture at a glance

```txt
[invoice-scanner (Expo)] ──upload image──▶ [InvoiceApi] ◀──CRUD/search── [invoice-dashboard (Angular)]
                                               │
                                               ├─ SQLite (invoiceocr.db)
                                               └─ IOcrService (Mock today, Real OCR later)
```

## Prerequisites

Install these once before touching any project:

- **.NET 8 SDK** — <https://dotnet.microsoft.com/download/dotnet/8.0>
- **Node.js 20.19+ or 22.12+** (Angular 21 requirement) — <https://nodejs.org>
- **Angular CLI** (global): `npm install -g @angular/cli@21`
- **EF Core CLI** (global): `dotnet tool install --global dotnet-ef`
- **Expo Go** on your phone (App Store / Google Play) if testing the mobile app on a physical device

Optional but useful: Android Studio (for Android emulator) or Xcode (for iOS simulator).

---

## 1. `InvoiceApi` — Backend API

ASP.NET Core 8 Web API with JWT auth, EF Core + SQLite, Swagger UI, and a swappable OCR service.

### Run locally (development)

```bash
cd InvoiceApi

# Restore NuGet packages
dotnet restore

# Apply migrations (auto-runs on startup too, but safe to run manually)
dotnet ef database update

# Run with hot reload
dotnet run
```

The API listens on **<http://0.0.0.0:5000>** (configured via `Kestrel.Endpoints.Http.Url` in `appsettings.json`). Swagger UI is available at **<http://localhost:5000/swagger>** in Development only.

**Default admin account** (seeded on first run):

- Username: `admin`
- Password: `Admin@123`

### Configuration

`appsettings.json` holds the SQLite connection string and JWT settings. For local dev, override via `appsettings.Development.json`. Keys to be aware of:

- `ConnectionStrings:DefaultConnection` — path to the SQLite file (`invoiceocr.db` by default, sits next to the binary)
- `Jwt:Key` / `Jwt:Issuer` / `Jwt:Audience` — JWT signing settings. Replace `Jwt:Key` with a real secret before any non-local deployment.
- `Kestrel:Endpoints:Http:Url` — bind address; change if port 5000 is taken.

### EF Core migrations

```bash
# After editing models, create a new migration
dotnet ef migrations add <MigrationName>

# Apply pending migrations
dotnet ef database update

# Reset the local DB: delete invoiceocr.db* files and re-run
```

### Swapping the OCR provider

The API ships with `MockOcrService` so the pipeline works end-to-end without a real OCR backend. When the real API is available:

1. Add `Services/RealOcrService.cs` implementing `IOcrService`.
2. In `Program.cs`, change the DI registration:

   ```csharp
   // From:
   builder.Services.AddScoped<IOcrService, MockOcrService>();
   // To:
   builder.Services.AddScoped<IOcrService, RealOcrService>();
   ```

### Production build

```bash
# Self-contained publish for win-x64 (change RID as needed: linux-x64, osx-arm64, etc.)
dotnet publish -c Release -r win-x64 --self-contained false -o ./publish

# Framework-dependent publish (smaller, requires .NET 8 runtime on target)
dotnet publish -c Release -o ./publish
```

Before deploying:

- Set `ASPNETCORE_ENVIRONMENT=Production` (this disables Swagger).
- Replace `Jwt:Key` with a strong secret (env var `Jwt__Key` overrides the JSON value).
- Decide where the SQLite file should live and update `ConnectionStrings__DefaultConnection` accordingly. For multi-instance deployments, migrate to a server DB (SQL Server / PostgreSQL) by swapping `UseSqlite` in `Program.cs`.
- Tighten the CORS policy — `AllowAnyOrigin` in `Program.cs` is dev-only.

Run the published binary with `dotnet InvoiceApi.dll` (or `./InvoiceApi` on a self-contained publish).

---

## 2. `invoice-scanner` — Mobile App (React Native / Expo)

Expo-managed React Native app. Handles login, camera/gallery capture, uploads to the API, and shows scan history.

### Run locally (development)

```bash
cd invoice-scanner

# Install dependencies
npm install

# Start the Metro bundler
npx expo start
```

Options from the Expo CLI prompt:

- Press `a` to open on an Android emulator
- Press `i` to open on an iOS simulator (macOS only)
- Scan the QR code with **Expo Go** on a physical device

### Pointing at the API

Edit `src/services/api.ts` and set `API_BASE` to match where the API is reachable **from the device running the app**:

| Device | `API_BASE` |
| --- | --- |
| Android emulator | `http://10.0.2.2:5000/api` (default) |
| iOS simulator | `http://localhost:5000/api` |
| Physical phone | `http://<your-pc-lan-ip>:5000/api` (e.g. `http://192.168.1.42:5000/api`) |

On a physical device, the phone must be on the same Wi-Fi as the dev machine, and Windows Firewall must allow inbound traffic on port 5000. Find the PC's LAN IP with `ipconfig` (Windows) or `ifconfig` / `ip a` (macOS/Linux).

### Production build (Expo EAS)

Expo's classic `expo build` is retired — use EAS Build:

```bash
# One-time setup
npm install -g eas-cli
eas login
eas build:configure

# Build Android APK/AAB
eas build --platform android

# Build iOS IPA (requires an Apple Developer account)
eas build --platform ios
```

Before building for production, replace the hard-coded `API_BASE` in `src/services/api.ts` with a production URL (ideally behind HTTPS). A quick hygiene pass: extract `API_BASE` into an `.env` via `expo-constants` / `app.config.js` so dev and prod builds don't ship with each other's URLs.

For internal testing without the full store workflow, `eas build --profile preview` produces a shareable APK / TestFlight build.

---

## 3. `invoice-dashboard` — Web Dashboard (Angular 17)

Angular 17 single-page app consuming the same API.

### Run locally (development)

```bash
cd invoice-dashboard

# Install dependencies
npm install

# Start dev server on http://localhost:4200
npm start           # equivalent to `ng serve`
```

Angular CLI reloads on save. `src/environments/environment.ts` already points at `http://localhost:5000/api`, which matches the API defaults above.

### Production build

```bash
# Outputs to dist/invoice-dashboard/
npm run build       # equivalent to `ng build` (production config is the default)
```

The `production` configuration in `angular.json` swaps `src/environments/environment.ts` for `environment.prod.ts` (which uses a relative `/api` path, assuming the API is reverse-proxied behind the same host).

### Deploying the build

The `dist/invoice-dashboard/` output is a static bundle. Ways to host it:

- **Static host** (Netlify, Vercel, GitHub Pages, Azure Static Web Apps) — add a rewrite rule so all unknown routes fall back to `index.html` (SPA routing), and configure the host/CDN to proxy `/api/*` to the API server (or switch `environment.prod.ts` back to an absolute API URL and enable CORS on the API).
- **Behind nginx / IIS** colocated with the API — serve `dist/invoice-dashboard/` as static content and reverse-proxy `/api/` to `http://localhost:5000/`, so the default `apiUrl: '/api'` in `environment.prod.ts` works as-is.
- **Docker** — two-stage build (`node:20` to build, `nginx:alpine` to serve) is the common pattern.

---

## End-to-end smoke test

Once all three projects are running locally:

1. Start the API: `cd InvoiceApi && dotnet run`
2. Start the dashboard: `cd invoice-dashboard && npm start` → open <http://localhost:4200>
3. Start the mobile app: `cd invoice-scanner && npx expo start` → open in Expo Go
4. Log into the mobile app with `admin` / `Admin@123`
5. Take / pick a photo of any document — the mock OCR service will generate fake invoice data
6. Check the mobile History tab for job status
7. Open the dashboard, log in with the same credentials, and the new invoice should be visible in the list

## Troubleshooting quick hits

- **Port 5000 already in use** — change `Kestrel:Endpoints:Http:Url` in `appsettings.json` and update the two client base URLs to match.
- **Mobile app can't reach the API on a physical device** — it's almost always Windows Firewall or a different Wi-Fi network. Try `curl http://<your-pc-ip>:5000/swagger/v1/swagger.json` from another machine on the same network to verify reachability.
- **`dotnet ef` not found** — install the global tool: `dotnet tool install --global dotnet-ef`.
- **Angular CLI version mismatch** — project pins `^17.3.0`; install a matching CLI: `npm install -g @angular/cli@17`.
- **Expo Go shows "Something went wrong"** — make sure your Expo Go app version supports SDK 55 (listed in `package.json`).
