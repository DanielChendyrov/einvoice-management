# Invoice Dashboard - Angular Web App

## Prerequisites

- Node.js 18+
- Angular CLI: `npm install -g @angular/cli`

## Quick Start

```bash
cd invoice-dashboard

# Install dependencies
npm install

# Start the dev server
ng serve
```

Open **<http://localhost:4200>** in your browser.

## Connecting to the API

The app points to `http://localhost:5000/api` by default. To change it, edit `src/environments/environment.ts`:

```ts
export const environment = {
  production: false,
  apiUrl: 'http://localhost:5000/api', // change this if needed
};
```

Make sure the **InvoiceApi** backend is running before you open the dashboard.

## Login

- Username: `admin`
- Password: `Admin@123`

All routes except `/login` are protected by an auth guard. JWT tokens are attached automatically via an HTTP interceptor.

## Pages

- **Dashboard** (`/dashboard`) - Overview stats and recent activity
- **Invoice List** (`/invoices`) - Search and browse all extracted invoices
- **Invoice Detail** (`/invoices/:id`) - Full invoice view
- **Invoice Edit** (`/invoices/:id/edit`) - Correct OCR results manually
- **Scan Upload** (`/scan`) - Upload an invoice image to trigger OCR

## Project Structure

```txt
src/app/
  core/
    guards/
      auth.guard.ts          - Redirects unauthenticated users to /login
    interceptors/
      jwt.interceptor.ts     - Attaches Bearer token to every request
    models/
      invoice.model.ts       - Invoice and line item types
    services/
      auth.service.ts        - Login, logout, token storage
      invoice.service.ts     - Invoice CRUD API calls
      scan.service.ts        - Scan job API calls
  features/
    auth/
      login.component.ts     - Login form
    dashboard/
      dashboard.component.ts - Stats overview
    invoices/
      invoice-list/          - Searchable invoice table
      invoice-detail/        - Read-only invoice view
      invoice-edit/          - Editable invoice form
    scan/
      scan-upload.component.ts - Image upload + job status polling
```

## Testing Flow

1. Start the InvoiceApi backend: `dotnet run` (in the `InvoiceApi` folder)
2. Start this app: `ng serve` (in this folder)
3. Open <http://localhost:4200> and log in with `admin` / `Admin@123`
4. Go to **Scan** and upload a photo taken from the mobile app
5. Once processed, the invoice appears in the **Invoice List**
6. Open it to view or edit the extracted data
