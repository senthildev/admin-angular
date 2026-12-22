import { Routes } from '@angular/router';
import { permissionGuard } from '../../core/guards/guards';
import { unsavedChangesGuard } from './unsaved-changes.guard';

export const FEEDS_ROUTES: Routes = [
  { path: '', loadComponent: () => import('./feeds-page').then((m) => m.FeedsPage) },
  {
    path: 'new', canActivate: [permissionGuard], canDeactivate: [unsavedChangesGuard], data: { permission: 'feeds.create', breadcrumb: 'New' },
    loadComponent: () => import('./feed-editor').then((m) => m.FeedEditorPage),
  },
  { path: ':id', canDeactivate: [unsavedChangesGuard], data: { breadcrumb: 'Edit' }, loadComponent: () => import('./feed-editor').then((m) => m.FeedEditorPage) },
];
