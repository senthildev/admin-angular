import { Routes } from '@angular/router';
import { permissionGuard } from '../../core/guards/guards';

export const USERS_ROUTES: Routes = [
  { path: '', loadComponent: () => import('./users-page').then((m) => m.UsersPage) },
  { path: 'roles', canActivate: [permissionGuard], data: { permission: 'roles.view', breadcrumb: 'Roles' }, loadComponent: () => import('./roles-page').then((m) => m.RolesPage) },
  { path: 'permissions', canActivate: [permissionGuard], data: { permission: 'roles.view', breadcrumb: 'Permissions' }, loadComponent: () => import('./permissions-page').then((m) => m.PermissionsPage) },
  { path: ':id', data: { breadcrumb: 'User' }, loadComponent: () => import('./user-detail').then((m) => m.UserDetailPage) },
];
