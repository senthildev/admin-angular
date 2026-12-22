import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { signal } from '@angular/core';
import { parseFirebaseConfig } from './configuration/runtime-config.service';
import { ThemeService, contrast, onColor } from './services/theme.service';
import { SiteService } from './services/site.service';
import { DEFAULT_SITE, presetTheme } from './services/theme-defaults';
import { AuthService } from './auth/auth.service';
import { Sidebar } from '../layout/sidebar/sidebar';

describe('parseFirebaseConfig', () => {
  it('reads the JavaScript snippet from the Firebase console', () => {
    const cfg = parseFirebaseConfig(`const firebaseConfig = {\n apiKey: "AIza123",\n authDomain: 'p.firebaseapp.com',\n projectId: "p-1",\n appId: "1:2:web:3"\n};`);
    expect(cfg).toEqual({ apiKey: 'AIza123', authDomain: 'p.firebaseapp.com', projectId: 'p-1', appId: '1:2:web:3' });
  });
  it('reads JSON and rejects garbage', () => {
    expect(parseFirebaseConfig('{"apiKey":"k","projectId":"p","appId":"a","authDomain":"d"}')?.projectId).toBe('p');
    expect(parseFirebaseConfig('hello')).toBeNull();
  });
});

describe('ThemeService', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideHttpClient()] });
  });

  it('applies the site theme and lets a user override light/dark without changing the site default', () => {
    const site = TestBed.inject(SiteService);
    const theme = TestBed.inject(ThemeService);
    site.set({ ...DEFAULT_SITE, theme: { ...presetTheme('blue'), defaultMode: 'light' } });
    TestBed.tick();
    expect(document.documentElement.style.getPropertyValue('--adm-primary')).toBe('#2563EB');
    theme.setUserMode('dark');
    TestBed.tick();
    expect(document.documentElement.dataset['theme']).toBe('dark');
    expect(site.site().theme.defaultMode).toBe('light');
    expect(localStorage.getItem('adm-theme-mode')).toBe('dark');
  });

  it('previews unsaved tokens and ignores invalid colours', () => {
    const theme = TestBed.inject(ThemeService);
    theme.setUserMode('light');
    theme.preview.set({ ...presetTheme('orange'), light: { ...presetTheme('orange').light, primary: 'red;}body{display:none' } });
    TestBed.tick();
    expect(document.documentElement.style.getPropertyValue('--adm-primary')).not.toContain('display');
  });

  it('picks readable text on primary', () => {
    expect(contrast('#FFFFFF', '#000000')).toBe(21);
    expect(onColor('#2563EB')).toBe('#FFFFFF');
    expect(onColor('#FFD34D')).toBe('#101828');
  });
});

describe('Sidebar', () => {
  function render(perms: string[], features: Record<string, boolean> = {}) {
    const auth = { can: (p: string) => perms.includes(p), featureOn: (f?: string) => !f || features[f] !== false, logout: vi.fn() };
    TestBed.configureTestingModule({
      imports: [Sidebar],
      providers: [provideRouter([]), provideHttpClient(), { provide: AuthService, useValue: auth }],
    });
    const f = TestBed.createComponent(Sidebar);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }
  const labels = (el: HTMLElement) => [...el.querySelectorAll('nav > ul > li > a span, nav > ul > li > button span')].map((s) => s.textContent?.trim());

  it('shows exactly the six top-level entries, in order, for a super admin', () => {
    const all = ['dashboard.view', 'users.view', 'feeds.view', 'channel.view', 'payment.view', 'profile.view', 'security.view'];
    expect(labels(render(all))).toEqual(['Dashboard', 'Users', 'Feeds', 'Channel', 'Payment', 'Settings']);
  });

  it('hides entries the user has no permission for', () => {
    expect(labels(render(['dashboard.view', 'feeds.view', 'profile.view']))).toEqual(['Dashboard', 'Feeds', 'Settings']);
  });

  it('expands Settings to its submenu', () => {
    const el = render(['dashboard.view', 'profile.view', 'security.view', 'subscription.view', 'website_settings.view', 'backup_settings.view', 'ai.view']);
    (el.querySelector('button.nav__link') as HTMLButtonElement).click();
    TestBed.tick();
    const sub = [...el.querySelectorAll('.nav--sub span')].map((s) => s.textContent?.trim());
    expect(sub).toEqual(['Profile', 'Security', 'Subscription', 'Website Settings', 'Backup Settings', 'AI Model', 'Logout']);
  });

  it('hides modules switched off in Feature Settings, even with permission', () => {
    const perms = ['dashboard.view', 'users.view', 'payment.view', 'profile.view', 'subscription.view', 'api.view', 'features.view'];
    const el = render(perms, { payment: false, subscription: false });
    expect(labels(el)).toEqual(['Dashboard', 'Users', 'Settings']);
    (el.querySelector('button.nav__link') as HTMLButtonElement).click();
    TestBed.tick();
    const sub = [...el.querySelectorAll('.nav--sub span')].map((s) => s.textContent?.trim());
    expect(sub).toEqual(['Profile', 'API & Integrations', 'Feature Settings', 'Logout']);
  });
});

void signal;
