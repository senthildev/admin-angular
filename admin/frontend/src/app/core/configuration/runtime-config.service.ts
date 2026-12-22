import { Injectable, inject, signal } from '@angular/core';
import { ApiService } from '../services/api.service';
import { FirebaseWebConfig, InstallStatus } from '../models/site.models';
import { environment } from '../../../environments/environment';

const LOCAL_KEY = 'adm-firebase-config';

/**
 * Where the Firebase web config comes from, in order:
 *  1. the config saved by the install wizard (returned by /install/status),
 *  2. Firebase Hosting's reserved /__/firebase/init.json (when served from Firebase Hosting),
 *  3. a config pasted in this browser during installation,
 *  4. a config built into this environment (environment.firebase), if any.
 * Nothing secret is involved: web configs are public identifiers.
 */
@Injectable({ providedIn: 'root' })
export class RuntimeConfigService {
  private readonly api = inject(ApiService);
  readonly status = signal<InstallStatus | null>(null);
  readonly config = signal<FirebaseWebConfig | null>(null);
  private inflight: Promise<InstallStatus> | null = null;

  /** Install status (also carries the public site settings once installed). Concurrent
   *  callers at startup (app initializer, guards, Firebase init) share one request. */
  loadStatus(force = false): Promise<InstallStatus> {
    const cached = this.status();
    if (cached && !force) return Promise.resolve(cached);
    if (this.inflight && !force) return this.inflight;
    const request = this.api.get<InstallStatus>('/install/status').then((s) => {
      this.status.set(s);
      if (s.webConfig) this.config.set(s.webConfig);
      return s;
    });
    this.inflight = request;
    const clear = () => {
      if (this.inflight === request) this.inflight = null;
    };
    request.then(clear, clear);
    return request;
  }

  /** Best available web config (may be null before installation). */
  async resolveConfig(): Promise<FirebaseWebConfig | null> {
    if (this.config()) return this.config();
    const s = await this.loadStatus().catch(() => null);
    if (s?.webConfig) return s.webConfig;
    const hosted = await this.hostingConfig();
    if (hosted) return hosted;
    return this.localConfig() ?? this.builtInConfig();
  }

  async hostingConfig(): Promise<FirebaseWebConfig | null> {
    try {
      const r = await fetch('/__/firebase/init.json', { cache: 'no-store' });
      if (!r.ok || !(r.headers.get('content-type') ?? '').includes('json')) return null;
      return (await r.json()) as FirebaseWebConfig;
    } catch {
      return null;
    }
  }

  localConfig(): FirebaseWebConfig | null {
    try {
      const raw = localStorage.getItem(LOCAL_KEY);
      return raw ? (JSON.parse(raw) as FirebaseWebConfig) : null;
    } catch {
      return null;
    }
  }

  /** The project's web config compiled into this build (null for the emulator build). */
  builtInConfig(): FirebaseWebConfig | null {
    return environment.firebase ? { ...environment.firebase } : null;
  }

  remember(config: FirebaseWebConfig): void {
    this.config.set(config);
    try {
      localStorage.setItem(LOCAL_KEY, JSON.stringify(config));
    } catch {
      /* private mode */
    }
  }
}

/**
 * Parses what people paste from the Firebase console: JSON, or the
 * `const firebaseConfig = { apiKey: "...", ... };` JavaScript snippet.
 */
export function parseFirebaseConfig(text: string): FirebaseWebConfig | null {
  const trimmed = text.trim();
  if (!trimmed) return null;
  const objText = trimmed.slice(trimmed.indexOf('{'), trimmed.lastIndexOf('}') + 1);
  if (!objText) return null;
  try {
    return JSON.parse(objText) as FirebaseWebConfig;
  } catch {
    /* not JSON: parse key: "value" pairs */
  }
  const out: Record<string, string> = {};
  for (const m of objText.matchAll(/([A-Za-z]+)\s*:\s*["'`]([^"'`]+)["'`]/g)) out[m[1]!] = m[2]!;
  return out['apiKey'] && out['projectId'] ? (out as unknown as FirebaseWebConfig) : null;
}
