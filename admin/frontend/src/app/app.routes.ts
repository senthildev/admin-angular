import { Routes } from '@angular/router';
import { authGuard, guestGuard, installedGuard, notInstalledGuard, permissionGuard } from './core/guards/guards';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'dashboard' },
  { path: 'install', canActivate: [notInstalledGuard], title: 'Install', loadComponent: () => import('./features/install/install-wizard').then((m) => m.InstallWizard) },
  { path: 'login', canActivate: [installedGuard, guestGuard], title: 'Sign in', loadComponent: () => import('./features/auth/login-page').then((m) => m.LoginPage) },
  { path: 'login/verify', canActivate: [installedGuard], title: 'Two-step verification', loadComponent: () => import('./features/auth/mfa-page').then((m) => m.MfaPage) },
  { path: 'forgot-password', canActivate: [installedGuard], title: 'Reset password', loadComponent: () => import('./features/auth/forgot-password').then((m) => m.ForgotPasswordPage) },
  {
    path: '',
    canActivate: [installedGuard, authGuard],
    loadComponent: () => import('./layout/admin-shell/admin-shell').then((m) => m.AdminShell),
    children: [
      { path: 'dashboard', canActivate: [permissionGuard], data: { permission: 'dashboard.view', breadcrumb: 'Dashboard' }, loadChildren: () => import('./features/dashboard/dashboard.routes').then((m) => m.DASHBOARD_ROUTES) },
      { path: 'users', canActivate: [permissionGuard], data: { permission: 'users.view', feature: 'users', breadcrumb: 'Users' }, loadChildren: () => import('./features/users/users.routes').then((m) => m.USERS_ROUTES) },
      { path: 'feeds', canActivate: [permissionGuard], data: { permission: 'feeds.view', feature: 'feeds', breadcrumb: 'Feeds' }, loadChildren: () => import('./features/feeds/feeds.routes').then((m) => m.FEEDS_ROUTES) },
      { path: 'channels', canActivate: [permissionGuard], data: { permission: 'channel.view', feature: 'channel', breadcrumb: 'Channel' }, loadChildren: () => import('./features/channels/channels.routes').then((m) => m.CHANNELS_ROUTES) },
      { path: 'payments', canActivate: [permissionGuard], data: { permission: 'payment.view', feature: 'payment', breadcrumb: 'Payment' }, loadChildren: () => import('./features/payments/payments.routes').then((m) => m.PAYMENTS_ROUTES) },
      {
        path: 'settings',
        data: { breadcrumb: 'Settings' },
        children: [
          { path: '', pathMatch: 'full', redirectTo: 'profile' },
          { path: 'profile', canActivate: [permissionGuard], data: { permission: 'profile.view', breadcrumb: 'Profile' }, loadComponent: () => import('./features/profile/profile-page').then((m) => m.ProfilePage) },
          { path: 'security', canActivate: [permissionGuard], data: { permission: 'security.view', breadcrumb: 'Security' }, loadComponent: () => import('./features/security/security-page').then((m) => m.SecurityPage) },
          { path: 'subscription', canActivate: [permissionGuard], data: { permission: 'subscription.view', feature: 'subscription', breadcrumb: 'Subscription' }, loadComponent: () => import('./features/subscription/subscription-page').then((m) => m.SubscriptionPage) },
          { path: 'website', canActivate: [permissionGuard], data: { permission: 'website_settings.view', feature: 'website', breadcrumb: 'Website Settings' }, loadComponent: () => import('./features/website/website-settings').then((m) => m.WebsiteSettingsPage) },
          { path: 'backup', canActivate: [permissionGuard], data: { permission: 'backup_settings.view', feature: 'backup', breadcrumb: 'Backup Settings' }, loadComponent: () => import('./features/backup/backup-page').then((m) => m.BackupPage) },
          { path: 'ai', canActivate: [permissionGuard], data: { permission: 'ai.view', feature: 'ai', breadcrumb: 'AI Model' }, loadComponent: () => import('./features/ai/ai-page').then((m) => m.AiPage) },
          { path: 'developers', canActivate: [permissionGuard], data: { permission: 'api.view', feature: 'api', breadcrumb: 'API & Integrations' }, loadComponent: () => import('./features/developer/developer-page').then((m) => m.DeveloperPage) },
          { path: 'features', canActivate: [permissionGuard], data: { permission: 'features.view', breadcrumb: 'Feature Settings' }, loadComponent: () => import('./features/feature-settings/feature-settings-page').then((m) => m.FeatureSettingsPage) },
        ],
      },
      { path: 'forbidden', loadComponent: () => import('./features/errors/forbidden-page').then((m) => m.ForbiddenPage) },
      { path: '**', loadComponent: () => import('./features/errors/not-found-page').then((m) => m.NotFoundPage) },
    ],
  },
];
