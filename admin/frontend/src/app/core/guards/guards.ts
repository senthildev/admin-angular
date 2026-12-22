import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from '../auth/auth.service';
import { RuntimeConfigService } from '../configuration/runtime-config.service';

/** Not installed yet → the install wizard. */
export const installedGuard: CanActivateFn = async () => {
  const router = inject(Router);
  const runtime = inject(RuntimeConfigService);
  try {
    const s = await runtime.loadStatus();
    return s.installed ? true : router.parseUrl('/install');
  } catch {
    return true; // API unreachable: let the page show its own error state
  }
};

/** The install wizard is only reachable before installation. */
export const notInstalledGuard: CanActivateFn = async () => {
  const router = inject(Router);
  const runtime = inject(RuntimeConfigService);
  try {
    const s = await runtime.loadStatus(true);
    return s.installed ? router.parseUrl('/login') : true;
  } catch {
    return true;
  }
};

/** Signed in, second factor done, profile loaded. */
export const authGuard: CanActivateFn = async (_route, state) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  await auth.start().catch(() => undefined);
  if (!auth.firebaseUser()) return router.createUrlTree(['/login'], { queryParams: { next: state.url } });
  const me = auth.me() ?? (await auth.loadMe().catch(() => null));
  if (auth.mfaPending()) return router.parseUrl('/login/verify');
  return me ? true : router.createUrlTree(['/login'], { queryParams: { next: state.url } });
};

/** Login page: already signed in → dashboard. */
export const guestGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  await auth.start().catch(() => undefined);
  if (auth.firebaseUser() && !auth.mfaPending()) {
    const me = auth.me() ?? (await auth.loadMe().catch(() => null));
    if (me) return router.parseUrl('/dashboard');
  }
  return true;
};

/** Route data `permission: 'users.view'` (or an array, any of). UI-only; the API enforces too.
 *  Route data `feature: 'payment'`: a module switched off in Feature Settings redirects to the dashboard. */
export const permissionGuard: CanActivateFn = (route) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  if (!auth.featureOn(route.data['feature'] as string | undefined)) return router.parseUrl('/dashboard');
  const needed = route.data['permission'] as string | string[] | undefined;
  if (!needed) return true;
  const list = Array.isArray(needed) ? needed : [needed];
  return list.some((p) => auth.can(p)) ? true : router.parseUrl('/forbidden');
};
