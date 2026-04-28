import { Routes } from '@angular/router';
import { authGuard } from '@core/guards/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    loadComponent: () =>
      import('@features/auth/login.component').then((m) => m.LoginComponent),
  },
  {
    path: '',
    canActivate: [authGuard],
    children: [
      {
        path: 'dashboard',
        loadComponent: () =>
          import('@features/dashboard/dashboard.component').then((m) => m.DashboardComponent),
      },
      {
        path: 'invoices',
        loadComponent: () =>
          import('@features/invoices/invoice-list/invoice-list.component').then(
            (m) => m.InvoiceListComponent
          ),
      },
      {
        path: 'invoices/:id',
        loadComponent: () =>
          import('@features/invoices/invoice-detail/invoice-detail.component').then(
            (m) => m.InvoiceDetailComponent
          ),
      },
      {
        path: 'invoices/:id/edit',
        loadComponent: () =>
          import('@features/invoices/invoice-edit/invoice-edit.component').then(
            (m) => m.InvoiceEditComponent
          ),
      },
      {
        path: 'scan',
        loadComponent: () =>
          import('@features/scan/scan-upload.component').then((m) => m.ScanUploadComponent),
      },
      { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
    ],
  },
  { path: '**', redirectTo: 'dashboard' },
];
