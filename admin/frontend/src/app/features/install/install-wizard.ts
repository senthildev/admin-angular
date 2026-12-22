import { Component, computed, inject, signal } from '@angular/core';
import { AbstractControl, FormControl, FormGroup, ReactiveFormsModule, ValidationErrors, Validators } from '@angular/forms';
import { Router } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatError, MatHint, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatProgressBar } from '@angular/material/progress-bar';
import { ApiService } from '../../core/services/api.service';
import { FirebaseService } from '../../core/services/firebase.service';
import { RuntimeConfigService, parseFirebaseConfig } from '../../core/configuration/runtime-config.service';
import { SiteService } from '../../core/services/site.service';
import { AuthService } from '../../core/auth/auth.service';
import { FirebaseWebConfig, InstallStatus } from '../../core/models/site.models';
import { ApiError } from '../../core/models/api.models';
import { CloudProject, ProjectProvisioner } from './project-provisioner.service';

type Step = 'connect' | 'provision' | 'verify' | 'admin' | 'branding' | 'done';
interface Check {
  id: string;
  label: string;
  ok: boolean;
  detail: string;
}

const TOKEN_KEY = 'adm-install-token';
const CLOUD_SCOPE = 'https://www.googleapis.com/auth/cloud-platform';

export function passwordStrength(p: string): { score: number; label: string } {
  let score = 0;
  if (p.length >= 12) score++;
  if (p.length >= 16) score++;
  if (/[A-Z]/.test(p) && /[a-z]/.test(p)) score++;
  if (/\d/.test(p)) score++;
  if (/[^A-Za-z0-9]/.test(p)) score++;
  return { score, label: ['Very weak', 'Weak', 'Fair', 'Good', 'Strong', 'Very strong'][score]! };
}

function strongPassword(c: AbstractControl): ValidationErrors | null {
  const v = String(c.value ?? '');
  return v.length >= 12 && /[A-Z]/.test(v) && /[a-z]/.test(v) && /\d/.test(v) && /[^A-Za-z0-9]/.test(v) ? null : { weak: true };
}

/**
 * First-run setup: connect Firebase → (or provision a project with Google) → prove ownership →
 * create the default Super Admin → branding → done (signs in and opens the dashboard).
 */
@Component({
  selector: 'adm-install-wizard',
  imports: [ReactiveFormsModule, MatButton, MatIconButton, MatFormField, MatLabel, MatError, MatHint, MatSuffix, MatInput, MatIcon, MatProgressSpinner, MatProgressBar],
  templateUrl: './install-wizard.html',
  styleUrl: './install-wizard.scss',
})
export class InstallWizard {
  private readonly api = inject(ApiService);
  private readonly firebase = inject(FirebaseService);
  private readonly runtime = inject(RuntimeConfigService);
  private readonly site = inject(SiteService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  protected readonly provisioner = inject(ProjectProvisioner);

  protected readonly steps: { id: Step; label: string }[] = [
    { id: 'connect', label: 'Connect Firebase' },
    { id: 'verify', label: 'Verify ownership' },
    { id: 'admin', label: 'Admin account' },
    { id: 'branding', label: 'Project details' },
    { id: 'done', label: 'Finish' },
  ];
  protected readonly step = signal<Step>('connect');
  protected readonly stepIndex = computed(() => Math.max(0, this.steps.findIndex((s) => s.id === (this.step() === 'provision' ? 'connect' : this.step()))));
  protected readonly status = signal<InstallStatus | null>(null);
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  // Step 1
  protected readonly configText = new FormControl('', { nonNullable: true, validators: [Validators.required] });
  protected readonly checks = signal<Check[]>([]);
  protected readonly verifiedConfig = signal<FirebaseWebConfig | null>(null);
  protected readonly connectFailed = signal(false);

  // Provisioning
  protected readonly projects = signal<CloudProject[]>([]);
  protected readonly provisionLog = signal<string[]>([]);
  protected readonly newProject = new FormGroup({
    projectId: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[a-z][a-z0-9-]{4,28}[a-z0-9]$/)] }),
    displayName: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(30)] }),
  });

  // Step 2
  protected readonly setupCode = new FormControl('', { nonNullable: true });
  protected installToken = sessionStorage.getItem(TOKEN_KEY) ?? '';

  // Step 3
  protected readonly showPassword = signal(false);
  protected readonly admin = new FormGroup({
    displayName: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(100)] }),
    email: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.email] }),
    username: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[^@/]+$/), Validators.maxLength(50)] }),
    password: new FormControl('', { nonNullable: true, validators: [Validators.required, strongPassword] }),
    confirm: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
  });
  protected readonly strength = signal(passwordStrength(''));
  private createdAdmin: { identifier: string; password: string } | null = null;

  // Step 4
  protected readonly branding = new FormGroup({
    name: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(80)] }),
    supportEmail: new FormControl('', { nonNullable: true, validators: [Validators.email] }),
    supportPhone: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^[+]?[0-9 ()-]{6,20}$/)] }),
  });
  protected readonly logoUrl = signal('');
  protected readonly logoBusy = signal(false);

  constructor() {
    this.admin.controls.password.valueChanges.subscribe((v) => this.strength.set(passwordStrength(v)));
    void this.init();
  }

  private async init(): Promise<void> {
    try {
      const s = await this.runtime.loadStatus(true);
      this.status.set(s);
      const cfg = s.webConfig ?? (await this.runtime.hostingConfig()) ?? this.runtime.localConfig() ?? this.runtime.builtInConfig();
      if (cfg) this.configText.setValue(JSON.stringify(cfg, null, 2));
      if (s.state === 'claimed' && this.installToken) this.step.set('admin');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'The admin API is not reachable. Check that the backend is deployed.');
    }
  }

  // ---- Step 1: connect ----------------------------------------------------------------------
  async verifyConfig(): Promise<void> {
    const cfg = parseFirebaseConfig(this.configText.value);
    if (!cfg) {
      this.error.set('Paste the firebaseConfig object from Firebase console → Project settings → Your apps.');
      return;
    }
    await this.run(async () => {
      const res = await this.api.post<{ ok: boolean; checks: Check[]; webConfig: FirebaseWebConfig | null }>('/install/verify-config', { config: cfg });
      this.checks.set(res.checks);
      this.connectFailed.set(!res.ok);
      if (res.ok && res.webConfig) {
        this.verifiedConfig.set(res.webConfig);
        this.runtime.remember(res.webConfig);
        await this.firebase.init(res.webConfig);
      }
    });
  }

  continueToVerify(): void {
    this.step.set('verify');
  }

  // ---- Provisioning with Google ----------------------------------------------------------------
  async googleForProvisioning(): Promise<void> {
    await this.run(async () => {
      const token = await this.googleToken();
      this.provisioner.setToken(token);
      this.projects.set(await this.provisioner.listFirebaseProjects());
      this.step.set('provision');
    });
  }

  async useProject(projectId: string): Promise<void> {
    this.provisionLog.set([]);
    await this.run(async () => {
      const cfg = await this.provisioner.webConfig(projectId, (m) => this.provisionLog.update((l) => [...l, m]));
      this.configText.setValue(JSON.stringify(cfg, null, 2));
      this.step.set('connect');
      await this.verifyConfig();
    });
  }

  async createProject(): Promise<void> {
    if (this.newProject.invalid) {
      this.newProject.markAllAsTouched();
      return;
    }
    const { projectId, displayName } = this.newProject.getRawValue();
    this.provisionLog.set([]);
    await this.run(async () => {
      await this.provisioner.createProject(projectId, displayName, (m) => this.provisionLog.update((l) => [...l, m]));
      await this.useProject(projectId);
    });
  }

  // ---- Step 2: ownership --------------------------------------------------------------------------
  async verifyWithGoogle(): Promise<void> {
    await this.run(async () => {
      const accessToken = await this.googleToken();
      const auth = await this.firebase.auth();
      const idToken = await auth.currentUser!.getIdToken();
      const res = await this.api.post<{ installToken: string }>('/install/claim', { method: 'google', googleAccessToken: accessToken });
      void idToken; // sent by the interceptor as the bearer token
      this.saveToken(res.installToken);
      // The installer's Google session is only for this proof; the admin signs in with the new account later.
      const a = await import('firebase/auth');
      await a.signOut(auth);
      this.step.set('admin');
    });
  }

  async verifyWithCode(): Promise<void> {
    await this.run(async () => {
      const res = await this.api.post<{ installToken: string }>('/install/claim', { method: 'setup_code', code: this.setupCode.value });
      this.saveToken(res.installToken);
      this.step.set('admin');
    });
  }

  // ---- Step 3: admin -------------------------------------------------------------------------------
  async createAdmin(): Promise<void> {
    const v = this.admin.getRawValue();
    if (this.admin.invalid || v.password !== v.confirm) {
      this.admin.markAllAsTouched();
      if (v.password !== v.confirm) this.error.set('The passwords do not match.');
      return;
    }
    await this.run(async () => {
      await this.api.post('/install/admin', { installToken: this.installToken, email: v.email, username: v.username.toLowerCase(), password: v.password, displayName: v.displayName });
      this.createdAdmin = { identifier: v.username.toLowerCase(), password: v.password };
      this.branding.controls.supportEmail.setValue(v.email);
      this.step.set('branding');
    });
  }

  // ---- Step 4: branding -----------------------------------------------------------------------------
  async uploadLogo(event: Event): Promise<void> {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      this.error.set('Logos must be under 2 MB.');
      return;
    }
    this.logoBusy.set(true);
    this.error.set('');
    try {
      const res = await this.api.upload<{ url: string }>('/install/logo', file, { installToken: this.installToken });
      this.logoUrl.set(res.url);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Upload failed.');
    } finally {
      this.logoBusy.set(false);
    }
  }

  async finish(): Promise<void> {
    if (this.branding.invalid) {
      this.branding.markAllAsTouched();
      return;
    }
    await this.run(async () => {
      const b = this.branding.getRawValue();
      await this.api.post('/install/branding', { installToken: this.installToken, name: b.name, logoUrl: this.logoUrl(), supportEmail: b.supportEmail, supportPhone: b.supportPhone });
      const status = await this.api.post<InstallStatus>('/install/complete', { installToken: this.installToken });
      sessionStorage.removeItem(TOKEN_KEY);
      this.runtime.status.set(status);
      if (status.site) this.site.set(status.site);
      this.step.set('done');
      if (this.createdAdmin) {
        await this.auth.login(this.createdAdmin.identifier, this.createdAdmin.password);
        this.createdAdmin = null;
        await this.router.navigateByUrl('/dashboard');
      } else {
        await this.router.navigateByUrl('/login');
      }
    });
  }

  // ---- helpers ----------------------------------------------------------------------------------------
  private async googleToken(): Promise<string> {
    const [auth, a] = await Promise.all([this.firebase.auth(), import('firebase/auth')]);
    const provider = new a.GoogleAuthProvider();
    provider.addScope(CLOUD_SCOPE);
    provider.setCustomParameters({ prompt: 'select_account' });
    const result = await a.signInWithPopup(auth, provider);
    const token = a.GoogleAuthProvider.credentialFromResult(result)?.accessToken;
    if (!token) throw new Error('Google did not return an access token.');
    return token;
  }

  private saveToken(token: string): void {
    this.installToken = token;
    sessionStorage.setItem(TOKEN_KEY, token);
  }

  private async run(fn: () => Promise<void>): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    try {
      await fn();
    } catch (err) {
      const message = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Something went wrong.';
      this.error.set(message.includes('auth/popup-closed') ? 'The Google window was closed before finishing.' : message);
      if (err instanceof ApiError && ['install_token_invalid', 'install_token_expired'].includes(err.code)) {
        sessionStorage.removeItem(TOKEN_KEY);
        this.step.set('verify');
      }
    } finally {
      this.busy.set(false);
    }
  }
}
