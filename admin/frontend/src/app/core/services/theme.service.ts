import { DOCUMENT, Injectable, computed, effect, inject, signal } from '@angular/core';
import { Theme, ThemeMode, ThemeTokens } from '../models/site.models';
import { SiteService } from './site.service';

const MODE_KEY = 'adm-theme-mode';
const HEX = /^#[0-9a-f]{6}$/i;

/**
 * Applies the theme at runtime: the system default comes from Website Settings; a user may
 * override light/dark/system for themselves (stored per user via the API and cached locally
 * for an early, flash-free first paint). Tokens are validated hex values only.
 */
@Injectable({ providedIn: 'root' })
export class ThemeService {
  private readonly doc = inject(DOCUMENT);
  private readonly site = inject(SiteService);
  private readonly media = typeof this.doc.defaultView?.matchMedia === 'function' ? this.doc.defaultView.matchMedia('(prefers-color-scheme: dark)') : null;

  /** The signed-in user's override, or null to follow the system default. */
  readonly userMode = signal<ThemeMode | null>(readLocalMode());
  /** Live preview tokens from the theme editor (not saved). */
  readonly preview = signal<Theme | null>(null);
  private readonly systemDark = signal(!!this.media?.matches);

  readonly mode = computed<ThemeMode>(() => this.userMode() ?? this.site.site().theme.defaultMode ?? 'light');
  readonly isDark = computed(() => (this.mode() === 'system' ? this.systemDark() : this.mode() === 'dark'));
  /** Bumps whenever applied colours change, so charts can re-read CSS variables. */
  readonly version = signal(0);

  constructor() {
    this.media?.addEventListener?.('change', (e) => this.systemDark.set(e.matches));
    effect(() => {
      const theme = this.preview() ?? this.site.site().theme;
      this.apply(this.isDark() ? theme.dark : theme.light, this.isDark());
    });
    effect(() => {
      const b = this.site.site().branding;
      this.doc.title = b.name || 'Admin Panel';
      if (b.faviconUrl) {
        // A custom favicon replaces every built-in icon link (browsers prefer the SVG one otherwise).
        const links = Array.from(this.doc.querySelectorAll<HTMLLinkElement>('link[rel="icon"]'));
        const link = links.shift() ?? this.doc.head.appendChild(this.doc.createElement('link'));
        links.forEach((l) => l.remove());
        link.rel = 'icon';
        link.removeAttribute('type');
        link.removeAttribute('sizes');
        link.href = b.faviconUrl;
      }
    });
  }

  setUserMode(mode: ThemeMode | null): void {
    this.userMode.set(mode);
    try {
      if (mode) localStorage.setItem(MODE_KEY, mode);
      else localStorage.removeItem(MODE_KEY);
    } catch {
      /* ignore */
    }
  }

  private apply(t: ThemeTokens, dark: boolean): void {
    const root = this.doc.documentElement;
    root.dataset['theme'] = dark ? 'dark' : 'light';
    const map: Record<keyof ThemeTokens, string> = {
      primary: '--adm-primary', secondary: '--adm-secondary', accent: '--adm-accent', background: '--adm-bg',
      surface: '--adm-surface', text: '--adm-text', textMuted: '--adm-text-muted', border: '--adm-border',
      success: '--adm-success', warning: '--adm-warning', error: '--adm-error',
    };
    for (const [key, cssVar] of Object.entries(map) as [keyof ThemeTokens, string][]) {
      const v = t[key];
      if (HEX.test(v)) root.style.setProperty(cssVar, v);
    }
    root.style.setProperty('--adm-on-primary', onColor(t.primary));
    this.version.update((v) => v + 1);
  }
}

function readLocalMode(): ThemeMode | null {
  try {
    const v = localStorage.getItem(MODE_KEY);
    return v === 'light' || v === 'dark' || v === 'system' ? v : null;
  } catch {
    return null;
  }
}

function luminance(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!;
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p) as [number, number];
  return Math.round(((x + 0.05) / (y + 0.05)) * 100) / 100;
}

/** White or near-black text, whichever reads better on the given colour. */
export function onColor(bg: string): string {
  if (!HEX.test(bg)) return '#ffffff';
  return contrast(bg, '#FFFFFF') >= contrast(bg, '#101828') ? '#FFFFFF' : '#101828';
}

/** Reads a CSS variable (for charts). */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
