import { Component, computed, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatError, MatHint, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { EmailChangeDialog } from './email-change-dialog';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { COUNTRIES, LANGUAGES, Profile, timeZones } from './profile.models';
import { HasUnsavedChanges } from './unsaved-changes.guard';

const FIELDS = ['displayName', 'username', 'address', 'state', 'postalCode', 'country', 'language', 'timezone'] as const;
type Field = (typeof FIELDS)[number];

/** Settings → Profile: the signed-in user's own details. */
@Component({
  selector: 'adm-profile-page',
  imports: [ReactiveFormsModule, RouterLink, DatePipe, MatButton, MatFormField, MatLabel, MatError, MatHint, MatSuffix, MatInput, MatSelect, MatOption,
    MatIcon, MatProgressSpinner, PageHeader, StatusChip, StateView],
  templateUrl: './profile-page.html',
  styleUrl: './profile-page.scss',
  host: { '(window:beforeunload)': 'onBeforeUnload($event)' },
})
export class ProfilePage implements HasUnsavedChanges {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly dialog = inject(MatDialog);
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  protected readonly languages = LANGUAGES;
  protected readonly countries = COUNTRIES;
  protected readonly zones = timeZones();
  protected readonly profile = signal<Profile | null>(null);
  protected readonly loadError = signal('');
  protected readonly saving = signal(false);
  protected readonly uploading = signal(false);
  protected readonly canEdit = computed(() => this.auth.can('profile.edit'));

  readonly form = new FormGroup({
    displayName: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(100)] }),
    username: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[^@/]+$/), Validators.maxLength(50)] }),
    address: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(300)] }),
    state: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(100)] }),
    postalCode: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^[A-Za-z0-9 -]{3,12}$/)] }),
    country: new FormControl('', { nonNullable: true }),
    language: new FormControl('en', { nonNullable: true }),
    timezone: new FormControl('', { nonNullable: true }),
  });

  constructor() {
    void this.load();
  }

  private async load(): Promise<void> {
    try {
      const p = await this.api.get<Profile>('/profile');
      this.apply(p);
      const token = this.route.snapshot.queryParamMap.get('confirmEmail');
      if (token) await this.confirmEmail(token);
    } catch (err) {
      this.loadError.set(err instanceof ApiError ? err.message : 'Your profile could not be loaded.');
    }
  }

  private apply(p: Profile): void {
    this.profile.set(p);
    this.form.reset(Object.fromEntries(FIELDS.map((f) => [f, (p[f] as string) ?? ''])) as Record<Field, string>);
    if (!this.canEdit()) this.form.disable();
  }

  hasUnsavedChanges(): boolean {
    return this.form.dirty;
  }

  protected onBeforeUnload(e: BeforeUnloadEvent): void {
    if (this.form.dirty) e.preventDefault();
  }

  protected discard(): void {
    const p = this.profile();
    if (p) this.apply(p);
  }

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const changes = Object.fromEntries(FIELDS.filter((f) => this.form.controls[f].dirty).map((f) => [f, f === 'username' ? v[f].toLowerCase() : v[f]]));
    if (!Object.keys(changes).length) return;
    this.saving.set(true);
    try {
      const p = await this.api.patch<Profile>('/profile', changes);
      this.apply(p);
      await this.auth.loadMe();
      this.notify.success('Profile saved.');
    } catch (err) {
      if (err instanceof ApiError) {
        for (const [field, msg] of Object.entries(err.fieldErrors())) this.form.get(field)?.setErrors({ server: msg });
      }
      this.notify.error(err);
    } finally {
      this.saving.set(false);
    }
  }

  protected async uploadPhoto(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      this.notify.error(new Error('Photos must be under 5 MB.'));
      return;
    }
    this.uploading.set(true);
    try {
      const p = await this.api.upload<Profile>('/profile/photo', file);
      this.profile.update((cur) => (cur ? { ...cur, photoURL: p.photoURL } : p));
      await this.auth.loadMe();
      this.notify.success('Photo updated.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.uploading.set(false);
    }
  }

  protected async removePhoto(): Promise<void> {
    try {
      const p = await this.api.delete<Profile>('/profile/photo');
      this.profile.update((cur) => (cur ? { ...cur, photoURL: p.photoURL } : p));
      await this.auth.loadMe();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected async changeEmail(): Promise<void> {
    const ref = this.dialog.open(EmailChangeDialog, { data: { current: this.profile()?.email ?? '' }, width: '440px', maxWidth: 'calc(100vw - 32px)' });
    const res = (await firstValueFrom(ref.afterClosed())) as { email: string; password: string } | undefined;
    if (!res) return;
    try {
      await this.api.post('/profile/email', { email: res.email.trim(), password: res.password });
      this.profile.update((p) => (p ? { ...p, pendingEmail: res.email.trim().toLowerCase() } : p));
      this.notify.success(`Confirmation link sent to ${res.email}.`);
    } catch (err) {
      this.notify.error(err);
    }
  }

  private async confirmEmail(token: string): Promise<void> {
    try {
      const p = await this.api.post<Profile>('/profile/email/confirm', { token });
      this.apply(p);
      this.notify.success('Your new email address is confirmed.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      void this.router.navigate([], { queryParams: {}, replaceUrl: true });
    }
  }

  protected async deactivate(): Promise<void> {
    const res = await this.confirm.ask({
      title: 'Deactivate your account?',
      message: 'You will be signed out everywhere and won\'t be able to sign in until an administrator reactivates you.\nThis does not delete your data.',
      confirmLabel: 'Deactivate',
      danger: true,
      typeToConfirm: 'DEACTIVATE',
      requirePassword: true,
    });
    if (!res.confirmed) return;
    try {
      await this.api.post('/profile/deactivate', { password: res.password, confirm: 'DEACTIVATE' });
      this.form.markAsPristine();
      await this.auth.clear();
      await this.router.navigateByUrl('/login');
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected initials(): string {
    const n = this.profile()?.displayName || this.profile()?.email || '?';
    return n.split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('');
  }
}
