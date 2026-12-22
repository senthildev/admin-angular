import { Routes } from '@angular/router';

export const CHANNELS_ROUTES: Routes = [
  { path: '', loadComponent: () => import('./channels-page').then((m) => m.ChannelsPage) },
];
