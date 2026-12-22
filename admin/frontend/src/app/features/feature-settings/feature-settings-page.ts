import { Component, computed, inject, signal } from '@angular/core';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';

interface Feature {
  id: string;
  label: string;
  icon: string;
  description: string;
  enabled: boolean;
}

/** Feature Settings: switch console modules on or off for everyone (side menu + pages). */
@Component({
  selector: 'adm-feature-settings-page',
  imports: [MatButton, MatIcon, MatSlideToggle, PageHeader, StateView],
  template: `
    <adm-page-header title="Feature Settings" subtitle="Choose which modules appear in the side menu for every console user." />

    @if (loading()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" /></div>
    } @else {
      <section class="adm-card" aria-labelledby="modules-title">
        <div class="adm-card__head">
          <h2 id="modules-title">Modules</h2>
          <span class="adm-muted">{{ onCount() }} of {{ draft().length }} on</span>
        </div>
        <ul class="features">
          @for (f of draft(); track f.id) {
            <li [class.is-off]="!f.enabled">
              <span class="icon" aria-hidden="true"><mat-icon>{{ f.icon }}</mat-icon></span>
              <div class="text">
                <strong [id]="'f-' + f.id">{{ f.label }}</strong>
                <span class="adm-muted">{{ f.description }}</span>
              </div>
              <mat-slide-toggle [checked]="f.enabled" (change)="set(f.id, $event.checked)" [disabled]="!canManage() || saving()"
                [attr.aria-labelledby]="'f-' + f.id" />
            </li>
          }
        </ul>
        <p class="adm-note note">
          <mat-icon>info</mat-icon>
          <span>A module that's off disappears from the side menu and its pages open the dashboard instead. Data and API endpoints
            are kept, so switching it back on restores everything. Dashboard, Profile, Security and Feature Settings are always on.</span>
        </p>
        @if (canManage()) {
          <div class="adm-actions foot">
            <button mat-button type="button" (click)="reset()" [disabled]="!dirty() || saving()">Discard</button>
            <button mat-flat-button type="button" (click)="save()" [disabled]="!dirty() || saving()">{{ saving() ? 'Saving…' : 'Save changes' }}</button>
          </div>
        }
      </section>
    }
  `,
  styles: `
    .features { list-style: none; margin: 0; padding: 4px 0; }
    .features li { display: flex; align-items: center; gap: 14px; padding: 14px 20px; border-bottom: 1px solid var(--adm-border); }
    .features li:last-child { border-bottom: 0; }
    .icon { display: grid; place-items: center; width: 40px; height: 40px; flex: none; border-radius: 12px; background: var(--adm-tint); color: var(--adm-primary-strong); }
    .is-off .icon { background: var(--adm-neutral-soft); color: var(--adm-text-muted); }
    .text { display: grid; gap: 2px; flex: 1; min-width: 0; }
    .text strong { font-weight: 600; }
    .is-off .text strong { color: var(--adm-text-muted); }
    .note { display: flex; gap: 10px; align-items: flex-start; margin: 4px 20px 16px; font-size: 13px; mat-icon { flex: none; color: var(--adm-primary-strong); } }
    .foot { padding: 0 20px 20px; }
  `,
})
export class FeatureSettingsPage {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly notify = inject(NotifyService);

  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly saving = signal(false);
  private readonly saved = signal<Feature[]>([]);
  protected readonly draft = signal<Feature[]>([]);
  protected readonly canManage = computed(() => this.auth.can('features.manage_settings'));
  protected readonly onCount = computed(() => this.draft().filter((f) => f.enabled).length);
  protected readonly dirty = computed(() => this.draft().some((f, i) => f.enabled !== this.saved()[i]?.enabled));

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const res = await this.api.get<{ features: Feature[] }>('/settings/features');
      this.saved.set(res.features);
      this.draft.set(res.features.map((f) => ({ ...f })));
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Feature settings could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  protected set(id: string, enabled: boolean): void {
    this.draft.update((list) => list.map((f) => (f.id === id ? { ...f, enabled } : f)));
  }

  protected reset(): void {
    this.draft.set(this.saved().map((f) => ({ ...f })));
  }

  async save(): Promise<void> {
    this.saving.set(true);
    try {
      const enabled = Object.fromEntries(this.draft().map((f) => [f.id, f.enabled]));
      const res = await this.api.put<{ features: Feature[] }>('/settings/features', { enabled });
      this.saved.set(res.features);
      this.draft.set(res.features.map((f) => ({ ...f })));
      await this.auth.loadMe(); // refresh the side menu
      this.notify.success('Feature settings saved.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.saving.set(false);
    }
  }
}
