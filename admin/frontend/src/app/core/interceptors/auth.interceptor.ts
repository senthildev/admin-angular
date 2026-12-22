import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, from, switchMap, throwError } from 'rxjs';
import { environment } from '../../../environments/environment';
import { AuthService } from '../auth/auth.service';

const PUBLIC = ['/install/', '/site/public', '/auth/login', '/auth/password-reset', '/health'];

/** Adds the Firebase ID token, console session and a request id to admin API calls. */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.startsWith(environment.apiBase)) return next(req);
  const auth = inject(AuthService);
  const router = inject(Router);
  const path = req.url.slice(environment.apiBase.length);
  const isPublic = PUBLIC.some((p) => path.startsWith(p)) && !path.startsWith('/install/claim');
  const requestId = crypto.randomUUID().replace(/-/g, '').slice(0, 16);

  return from(isPublic ? Promise.resolve(null) : auth.idToken().catch(() => null)).pipe(
    switchMap((token) => {
      let headers = req.headers.set('X-Request-Id', requestId);
      if (token && !headers.has('Authorization')) headers = headers.set('Authorization', `Bearer ${token}`);
      const session = auth.sessionId();
      if (session && !isPublic) headers = headers.set('X-Session-Id', session);
      return next(req.clone({ headers }));
    }),
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401 && !isPublic) {
        const code = (err.error as { error?: { code?: string } })?.error?.code;
        if (code === 'mfa_required') {
          auth.mfaPending.set(true);
          void router.navigateByUrl('/login/verify');
        } else if (!path.startsWith('/auth/logout')) {
          void auth.clear().then(() => router.navigateByUrl('/login'));
        }
      }
      return throwError(() => err);
    }),
  );
};
