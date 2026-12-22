import { Injectable, inject } from '@angular/core';
import type { FirebaseApp } from 'firebase/app';
import type { Auth } from 'firebase/auth';
import type { FirebaseStorage } from 'firebase/storage';
import { environment } from '../../../environments/environment';
import { FirebaseWebConfig } from '../models/site.models';
import { RuntimeConfigService } from '../configuration/runtime-config.service';

/**
 * Firebase Web SDK (modular), initialised lazily from the runtime config. The console only
 * uses Firebase in the browser for sign-in and analytics; every privileged operation goes
 * through the admin API.
 */
@Injectable({ providedIn: 'root' })
export class FirebaseService {
  private readonly runtime = inject(RuntimeConfigService);
  private appPromise: Promise<FirebaseApp> | null = null;
  private authPromise: Promise<Auth> | null = null;

  /** Initialises (or re-initialises) with a given config, e.g. during installation. */
  async init(config?: FirebaseWebConfig): Promise<FirebaseApp> {
    const cfg = config ?? (await this.runtime.resolveConfig());
    if (!cfg) throw new Error('Firebase is not configured yet.');
    const { initializeApp, getApps, deleteApp } = await import('firebase/app');
    const existing = getApps()[0];
    if (existing && existing.options.projectId === cfg.projectId && existing.options.apiKey === cfg.apiKey) {
      return existing;
    }
    if (existing) await deleteApp(existing);
    this.authPromise = null;
    this.appPromise = Promise.resolve(initializeApp(cfg));
    return this.appPromise;
  }

  app(): Promise<FirebaseApp> {
    // A failed attempt (e.g. no config before installation) is not cached.
    this.appPromise ??= this.init().catch((err) => {
      this.appPromise = null;
      throw err;
    });
    return this.appPromise;
  }

  auth(): Promise<Auth> {
    this.authPromise ??= this.app().then(async (app) => {
      const a = await import('firebase/auth');
      const auth = a.initializeAuth(app, {
        persistence: [a.indexedDBLocalPersistence, a.browserLocalPersistence],
        popupRedirectResolver: a.browserPopupRedirectResolver,
      });
      const emu = environment.emulators;
      if (emu) a.connectAuthEmulator(auth, `http://${emu.host}:${emu.authPort}`, { disableWarnings: true });
      return auth;
    }).catch((err) => {
      this.authPromise = null;
      throw err;
    });
    return this.authPromise;
  }

  async storage(): Promise<FirebaseStorage> {
    const [app, s] = await Promise.all([this.app(), import('firebase/storage')]);
    const storage = s.getStorage(app);
    const emu = environment.emulators;
    if (emu) {
      try {
        s.connectStorageEmulator(storage, emu.host, emu.storagePort);
      } catch {
        /* already connected */
      }
    }
    return storage;
  }

  /** Analytics only after consent and only where supported. Never sends personal data. */
  async logEvent(name: string, params: Record<string, string | number | boolean> = {}): Promise<void> {
    if (localStorage.getItem('adm-analytics-consent') !== 'granted') return;
    const app = await this.app();
    const an = await import('firebase/analytics');
    if (!(await an.isSupported()) || !app.options.measurementId) return;
    an.logEvent(an.getAnalytics(app), name, params);
  }
}
