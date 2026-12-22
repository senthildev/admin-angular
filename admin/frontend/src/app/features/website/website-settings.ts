import { Component, computed, inject, signal } from '@angular/core';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatTabsModule } from '@angular/material/tabs';
import { MatFormField, MatLabel, MatError, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { SiteService } from '../../core/services/site.service';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { Theme } from '../../core/models/site.models';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { LANGUAGES, timeZones } from '../profile/profile.models';
import { HasUnsavedChanges } from '../profile/unsaved-changes.guard';
import { ThemeEditor, contrastIssues } from './theme-editor';
import { AnalyticsReport } from './analytics-report';
import { CURRENCIES, DATE_FORMATS, WebsiteSettings } from './website.models';

type Slot = 'logo' | 'compactLogo' | 'favicon';
const SLOT_FIELD: Record<Slot, 'logoUrl' | 'compactLogoUrl' | 'faviconUrl'> = { logo: 'logoUrl', compactLogo: 'compactLogoUrl', favicon: 'faviconUrl' };
const CONSENT_KEY = 'adm-analytics-consent';

/** Settings → Website Settings: branding, theme, analytics, general, footer. */
@Component({
  selector: 'adm-website-settings',
  imports: [ReactiveFormsModule, MatButton, MatIconButton, MatTabsModule, MatFormField, MatLabel, MatError, MatHint, MatInput, MatSelect, MatOption, MatSlideToggle,
    MatIcon, MatProgressSpinner, PageHeader, StateView, ThemeEditor, AnalyticsReport],
  templateUrl: './website-settings.html',
  styleUrl: './website-settings.scss',
  host: { '(window:beforeunload)': 'onBeforeUnload($event)' },
})
export class WebsiteSettingsPage implements HasUnsavedChanges {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly site = inject(SiteService);
  private readonly auth = inject(AuthService);

  protected readonly languages = LANGUAGES;
  protected readonly zones = timeZones();
  protected readonly dateFormats = DATE_FORMATS;
  protected readonly currencies = CURRENCIES;
  protected readonly canEdit = computed(() => this.auth.can('website_settings.edit'));
  protected readonly canManage = computed(() => this.auth.can('website_settings.manage_settings'));
  protected readonly loaded = signal<WebsiteSettings | null>(null);
  protected readonly loadError = signal('');
  protected readonly saving = signal(false);
  protected readonly uploading = signal<Slot | null>(null);
  protected readonly theme = signal<Theme | null>(null);
  protected readonly reportVersion = signal(0);
  protected readonly consent = signal(readConsent());

  readonly form = new FormGroup({
    branding: new FormGroup({
      name: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(80)] }),
      tagline: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(160)] }),
      logoUrl: new FormControl('', { nonNullable: true }),
      compactLogoUrl: new FormControl('', { nonNullable: true }),
      faviconUrl: new FormControl('', { nonNullable: true }),
      supportEmail: new FormControl('', { nonNullable: true, validators: [Validators.email] }),
      supportPhone: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^[+]?[0-9 ()-]{6,24}$/)] }),
      publicUrl: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^https?:\/\/.+/)] }),
      defaultLanguage: new FormControl('en', { nonNullable: true }),
      timezone: new FormControl('Asia/Kolkata', { nonNullable: true }),
    }),
    analytics: new FormGroup({
      measurementId: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^G-[A-Z0-9]{4,20}$/)] }),
      ga4PropertyId: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^\d{5,15}$/)] }),
      consentRequired: new FormControl(true, { nonNullable: true }),
    }),
    general: new FormGroup({
      maintenanceMode: new FormControl(false, { nonNullable: true }),
      allowNotifications: new FormControl(true, { nonNullable: true }),
      dateFormat: new FormControl('dd MMM yyyy', { nonNullable: true }),
      currency: new FormControl('INR', { nonNullable: true, validators: [Validators.pattern(/^[A-Z]{3}$/)] }),
    }),
    footer: new FormGroup({
      copyrightText: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(160)] }),
      copyrightYear: new FormControl(new Date().getFullYear(), { nonNullable: true, validators: [Validators.min(1990), Validators.max(2100)] }),
      links: new FormArray<FormGroup<{ label: FormControl<string>; url: FormControl<string> }>>([]),
    }),
  });

  protected get links() {
    return this.form.controls.footer.controls.links;
  }

  protected readonly themeDirty = computed(() => JSON.stringify(this.theme()) !== JSON.stringify(this.loaded()?.theme));
  protected readonly themeIssues = computed(() => {
    const t = this.theme();
    return t ? [...contrastIssues(t.light), ...contrastIssues(t.dark)] : [];
  });

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    try {
      const s = await this.api.get<WebsiteSettings>('/settings/website');
      this.apply(s);
    } catch (err) {
      this.loadError.set(err instanceof ApiError ? err.message : 'Website settings could not be loaded.');
    }
  }

  private apply(s: WebsiteSettings): void {
    this.loaded.set(s);
    this.theme.set(structuredClone(s.theme));
    this.links.clear();
    for (const l of s.footer.links ?? []) this.links.push(this.linkGroup(l.label, l.url));
    const { links: _links, ...footer } = s.footer;
    void _links;
    this.form.reset({ branding: s.branding, analytics: s.analytics, general: s.general, footer: { ...footer, links: s.footer.links ?? [] } });
    if (!this.canEdit()) this.form.disable();
    else if (!this.canManage()) this.form.controls.analytics.disable();
  }

  private linkGroup(label = '', url = '') {
    return new FormGroup({
      label: new FormControl(label, { nonNullable: true, validators: [Validators.required, Validators.maxLength(40)] }),
      url: new FormControl(url, { nonNullable: true, validators: [Validators.required, Validators.pattern(/^(https?:\/\/|\/).+/)] }),
    });
  }

  protected addLink(): void {
    if (this.links.length < 8) {
      this.links.push(this.linkGroup());
      this.form.markAsDirty();
    }
  }

  protected removeLink(i: number): void {
    this.links.removeAt(i);
    this.form.markAsDirty();
  }

  hasUnsavedChanges(): boolean {
    return this.form.dirty || this.themeDirty();
  }

  protected onBeforeUnload(e: BeforeUnloadEvent): void {
    if (this.hasUnsavedChanges()) e.preventDefault();
  }

  protected discard(): void {
    const s = this.loaded();
    if (s) this.apply(s);
  }

  async upload(slot: Slot, event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      this.notify.error(new Error('Images must be under 2 MB.'));
      return;
    }
    this.uploading.set(slot);
    try {
      const r = await this.api.upload<{ url: string }>('/settings/website/assets', file, { slot });
      const control = this.form.controls.branding.controls[SLOT_FIELD[slot]];
      control.setValue(r.url);
      control.markAsDirty();
      this.notify.info('Uploaded. Save to apply it.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.uploading.set(null);
    }
  }

  protected clearImage(slot: Slot): void {
    const control = this.form.controls.branding.controls[SLOT_FIELD[slot]];
    control.setValue('');
    control.markAsDirty();
  }

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.notify.error(new Error('Some fields need attention.'));
      return;
    }
    const theme = this.theme();
    if (!theme) return;
    if (this.themeIssues().length && this.themeDirty()) {
      this.notify.error(new Error('Fix the colour contrast warnings before saving the theme.'));
      return;
    }
    const v = this.form.getRawValue();
    const body: WebsiteSettings = { branding: v.branding, theme, analytics: v.analytics, general: v.general, footer: v.footer };
    this.saving.set(true);
    try {
      const saved = await this.api.put<WebsiteSettings>('/settings/website', body);
      this.apply(saved);
      this.site.set({ branding: saved.branding, theme: saved.theme, footer: saved.footer,
        analytics: { measurementId: saved.analytics.measurementId, consentRequired: saved.analytics.consentRequired } });
      this.reportVersion.update((n) => n + 1);
      this.notify.success('Website settings saved.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.saving.set(false);
    }
  }

  protected setConsent(granted: boolean): void {
    this.consent.set(granted);
    try {
      localStorage.setItem(CONSENT_KEY, granted ? 'granted' : 'denied');
    } catch {
      /* private mode */
    }
  }
}

function readConsent(): boolean {
  try {
    return localStorage.getItem(CONSENT_KEY) === 'granted';
  } catch {
    return false;
  }
}
