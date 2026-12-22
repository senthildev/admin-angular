import { ApplicationConfig, provideAppInitializer, provideBrowserGlobalErrorListeners, inject } from '@angular/core';
import { provideHttpClient, withFetch, withInterceptors } from '@angular/common/http';
import { provideRouter, withComponentInputBinding, withInMemoryScrolling, withRouterConfig } from '@angular/router';
import { MAT_FORM_FIELD_DEFAULT_OPTIONS } from '@angular/material/form-field';
import { MatIconRegistry } from '@angular/material/icon';
import { routes } from './app.routes';
import { authInterceptor } from './core/interceptors/auth.interceptor';
import { AuthService } from './core/auth/auth.service';
import { RuntimeConfigService } from './core/configuration/runtime-config.service';
import { SiteService } from './core/services/site.service';
import { ThemeService } from './core/services/theme.service';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes, withComponentInputBinding(), withInMemoryScrolling({ scrollPositionRestoration: 'top' }), withRouterConfig({ paramsInheritanceStrategy: 'always' })),
    provideHttpClient(withFetch(), withInterceptors([authInterceptor])),
    // Charts (Chart.js) are provided by the Chart component itself, so they load with the pages that use them.
    { provide: MAT_FORM_FIELD_DEFAULT_OPTIONS, useValue: { appearance: 'outline', subscriptSizing: 'dynamic' } },
    provideAppInitializer(() => {
      inject(MatIconRegistry).setDefaultFontSetClass('material-symbols-rounded');
      inject(ThemeService);
      const site = inject(SiteService);
      const runtime = inject(RuntimeConfigService);
      const auth = inject(AuthService);

      // Start everything the first route needs at once instead of one after another:
      //  - /install/status (install state + Firebase web config + public site settings),
      //  - the Firebase Auth SDK and the restore of the previous sign-in (needs the web config),
      //  - the shell and dashboard code when this browser has a console session.
      // Route guards await the same shared promises, so nothing is requested twice.
      const loading = site.load();
      void runtime.loadStatus().then((s) => (s.installed ? auth.start() : undefined)).catch(() => undefined);
      if (auth.sessionId()) {
        void import('./layout/admin-shell/admin-shell').catch(() => undefined);
        void import('./features/dashboard/dashboard-page').catch(() => undefined);
      }

      // A returning visitor already has branding/theme from the local cache: render now and
      // refresh in the background. First visit: wait, to avoid a flash of the default theme.
      return site.fromCache ? undefined : loading.then(() => undefined);
    }),
  ],
};
