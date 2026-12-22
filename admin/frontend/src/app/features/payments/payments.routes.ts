import { Routes } from '@angular/router';
import { permissionGuard } from '../../core/guards/guards';

export const PAYMENTS_ROUTES: Routes = [
  { path: '', loadComponent: () => import('./payments-page').then((m) => m.PaymentsPage) },
  { path: 'settings', canActivate: [permissionGuard], data: { permission: 'payment.manage_settings', breadcrumb: 'Settings' }, loadComponent: () => import('./payment-settings').then((m) => m.PaymentSettingsPage) },
  { path: 'transactions', data: { breadcrumb: 'Transactions' }, loadComponent: () => import('./transactions-page').then((m) => m.TransactionsPage) },
  { path: 'transactions/:id', data: { breadcrumb: 'Transaction' }, loadComponent: () => import('./transaction-detail').then((m) => m.TransactionDetailPage) },
];
