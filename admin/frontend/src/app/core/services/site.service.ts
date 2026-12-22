import { Injectable, inject, signal } from '@angular/core';
import { RuntimeConfigService } from '../configuration/runtime-config.service';
import { PublicSite } from '../models/site.models';
import { DEFAULT_SITE } from './theme-defaults';

const CACHE_KEY = 'adm-site';

/**
 * Public site settings (branding, theme, footer), shared by the shell, login and footer.
 * They arrive with /install/status (one request at startup instead of two) and are cached in
 * this browser, so a returning visitor gets the right branding and theme on the first paint.
 */
@Injectable({ providedIn: 'root' })
export class SiteService {
  private readonly runtime = inject(RuntimeConfigService);
  readonly site = signal<PublicSite>(DEFAULT_SITE);
  readonly loaded = signal(false);
  /** True when settings from a previous visit were applied before any request. */
  readonly fromCache: boolean;

  constructor() {
    const cached = readCache();
    if (cached) this.apply(cached);
    this.fromCache = !!cached;
  }

  async load(): Promise<PublicSite> {
    try {
      const status = await this.runtime.loadStatus();
      if (status.site) this.set(status.site);
    } catch {
      /* keep cached/default settings: the console still works with the built-in theme */
    }
    this.loaded.set(true);
    return this.site();
  }

  set(site: PublicSite): void {
    this.apply(site);
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify(site));
    } catch {
      /* private mode / storage full */
    }
  }

  private apply(site: PublicSite): void {
    this.site.set({ ...DEFAULT_SITE, ...site, branding: { ...DEFAULT_SITE.branding, ...site.branding } });
  }
}

function readCache(): PublicSite | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    const parsed = raw ? (JSON.parse(raw) as PublicSite) : null;
    return parsed && typeof parsed === 'object' && parsed.theme && parsed.branding ? parsed : null;
  } catch {
    return null;
  }
}
