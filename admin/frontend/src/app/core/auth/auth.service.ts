import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import type { User } from 'firebase/auth';
import { ApiService } from '../services/api.service';
import { FirebaseService } from '../services/firebase.service';
import { ThemeService } from '../services/theme.service';
import { ThemeMode } from '../models/site.models';
import { ApiError } from '../models/api.models';

export interface Me {
  uid: string;
  email: string;
  displayName: string;
  username: string;
  photoURL: string;
  role: string;
  permissions: string[];
  mfaEnabled: boolean;
  sessionId: string | null;
  preferences: { theme?: ThemeMode | null };
  /** Console modules switched on in Feature Settings (missing = on). */
  features?: Record<string, boolean>;
}

const SESSION_KEY = 'adm-session';

/**
 * Console authentication. Passwords are checked by the API (username or email), which returns
 * a Firebase custom token and a console session. Firebase keeps the user signed in; every API
 * request carries the ID token plus the session id (see authInterceptor).
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly api = inject(ApiService);
  private readonly firebase = inject(FirebaseService);
  private readonly theme = inject(ThemeService);
  private readonly router = inject(Router);

  readonly firebaseUser = signal<User | null | undefined>(undefined);
  readonly me = signal<Me | null>(null);
  readonly mfaPending = signal(false);
  readonly permissions = computed(() => new Set(this.me()?.permissions ?? []));
  private started: Promise<void> | null = null;

  /** Resolves once Firebase has restored (or not) the previous sign-in. */
  start(): Promise<void> {
    this.started ??= (async () => {
      const auth = await this.firebase.auth();
      const { onAuthStateChanged } = await import('firebase/auth');
      await new Promise<void>((resolve) => {
        let first = true;
        onAuthStateChanged(auth, (u) => {
          this.firebaseUser.set(u);
          if (!u) this.me.set(null);
          if (first) {
            first = false;
            resolve();
          }
        });
      });
    })().catch((err) => {
      this.started = null;
      throw err;
    });
    return this.started;
  }

  sessionId(): string | null {
    try {
      return localStorage.getItem(SESSION_KEY);
    } catch {
      return null;
    }
  }

  async idToken(): Promise<string | null> {
    const auth = await this.firebase.auth();
    return auth.currentUser ? auth.currentUser.getIdToken() : null;
  }

  can(permission: string): boolean {
    return this.permissions().has(permission);
  }

  /** Whether a console module is switched on in Feature Settings (unknown modules are on). */
  featureOn(feature: string | undefined): boolean {
    return !feature || this.me()?.features?.[feature] !== false;
  }

  async login(identifier: string, password: string): Promise<{ mfaRequired: boolean }> {
    const out = await this.api.post<{ customToken?: string; signInEmail?: string; sessionId: string; mfaRequired: boolean }>('/auth/login', {
      identifier,
      password,
    });
    localStorage.setItem(SESSION_KEY, out.sessionId);
    const [auth, a] = await Promise.all([this.firebase.auth(), import('firebase/auth')]);
    if (out.customToken) {
      await a.signInWithCustomToken(auth, out.customToken);
    } else if (out.signInEmail) {
      // Server verified the password but can't mint custom tokens: complete a normal sign-in.
      await a.signInWithEmailAndPassword(auth, out.signInEmail, password);
    } else {
      throw new Error('Sign-in could not be completed.');
    }
    this.mfaPending.set(out.mfaRequired);
    if (!out.mfaRequired) await this.loadMe();
    return { mfaRequired: out.mfaRequired };
  }

  async verifyMfa(code: string): Promise<void> {
    await this.api.post('/auth/mfa/verify', { code });
    this.mfaPending.set(false);
    await this.loadMe();
  }

  /** Loads the profile and permissions; null if signed out or not allowed. */
  async loadMe(): Promise<Me | null> {
    await this.start();
    if (!this.firebaseUser()) return null;
    try {
      const me = await this.api.get<Me>('/auth/me');
      this.me.set(me);
      this.mfaPending.set(false);
      if (me.preferences?.theme !== undefined) this.theme.setUserMode(me.preferences.theme ?? null);
      return me;
    } catch (err) {
      if (err instanceof ApiError && err.code === 'mfa_required') {
        this.mfaPending.set(true);
        return null;
      }
      if (err instanceof ApiError && [401, 403].includes(err.status)) {
        await this.clear();
        return null;
      }
      throw err;
    }
  }

  async sendPasswordReset(identifier: string): Promise<string> {
    const out = await this.api.post<{ message: string }>('/auth/password-reset', { identifier });
    return out.message;
  }

  async logout(redirect = true): Promise<void> {
    try {
      if (this.firebaseUser()) await this.api.post('/auth/logout');
    } catch {
      /* already ended */
    }
    await this.clear();
    if (redirect) await this.router.navigateByUrl('/login');
  }

  /** Signs out locally (after the server ended the session or rejected the token). */
  async clear(): Promise<void> {
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch {
      /* ignore */
    }
    this.me.set(null);
    this.mfaPending.set(false);
    const [auth, a] = await Promise.all([this.firebase.auth(), import('firebase/auth')]);
    await a.signOut(auth);
  }
}
