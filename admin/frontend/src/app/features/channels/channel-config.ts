import { Component, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { Clipboard } from '@angular/cdk/clipboard';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatHint, MatLabel, MatError, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { StatusChip } from '../../shared/components/status-chip';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { ChannelConfig, ChannelTestResult, ChannelType, ProviderSpec } from './channels.models';
import { CHANNEL_META, PROVIDER_LABELS, SECRET_LABELS, fieldDef } from './channel-fields';
import { ChannelsService } from './channels.service';

/** Configuration form for one channel. Secrets are write-only: the form shows masked hints. */
@Component({
  selector: 'adm-channel-config',
  imports: [DatePipe, ReactiveFormsModule, MatButton, MatIconButton, MatFormField, MatHint, MatLabel, MatError, MatSuffix, MatInput,
    MatSelect, MatOption, MatSlideToggle, MatIcon, MatTooltip, MatProgressSpinner, StatusChip],
  template: `
    <div class="adm-card">
      <div class="adm-card__head">
        <div class="title">
          <span class="title__icon"><mat-icon>{{ meta().icon }}</mat-icon></span>
          <div>
            <h2>{{ meta().label }}</h2>
            <p class="adm-muted">{{ meta().blurb }}</p>
          </div>
        </div>
        <adm-status-chip [status]="config().configured ? (config().enabled ? 'configured' : 'disabled') : 'unconfigured'"
          [label]="config().configured ? (config().enabled ? 'Configured' : 'Disabled') : 'Not configured'" />
      </div>

      <form class="adm-card__body body" [formGroup]="form" (ngSubmit)="save()">
        <div class="adm-form-grid">
          <mat-form-field>
            <mat-label>Provider</mat-label>
            <mat-select formControlName="provider">
              @for (p of providerNames(); track p) {
                <mat-option [value]="p">{{ providerLabel(p) }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <div class="toggle">
            <mat-slide-toggle formControlName="enabled">Channel enabled</mat-slide-toggle>
          </div>
        </div>

        @if (spec(); as s) {
          <h3 class="adm-section-title">Connection</h3>
          <div class="adm-form-grid" [formGroup]="fields">
            @for (key of s.fields; track key) {
              @let def = field(key);
              <mat-form-field>
                <mat-label>{{ def.label }}</mat-label>
                @if (def.type === 'select') {
                  <mat-select [formControlName]="key">
                    @for (o of def.options; track o.value) { <mat-option [value]="o.value">{{ o.label }}</mat-option> }
                  </mat-select>
                } @else {
                  <input matInput [formControlName]="key" [type]="def.type === 'number' ? 'number' : def.type || 'text'"
                    [placeholder]="def.placeholder || ''" [class.adm-mono]="def.mono" autocomplete="off" />
                }
                @if (def.hint) { <mat-hint>{{ def.hint }}</mat-hint> }
                <mat-error>{{ def.label }} is required.</mat-error>
              </mat-form-field>
            }
          </div>

          <h3 class="adm-section-title">Credentials</h3>
          <p class="adm-muted small">Stored encrypted on the server. They are never shown again; replace them to change.</p>
          <div class="adm-form-grid" [formGroup]="secretForm">
            @for (key of s.secrets; track key) {
              @if (config().secrets[key] && !replacing().has(key)) {
                <div class="secret">
                  <span class="secret__label">{{ secretLabel(key) }}</span>
                  <span class="secret__hint adm-mono">{{ config().secrets[key] }}</span>
                  @if (canEdit()) { <button mat-button type="button" (click)="replace(key)">Replace</button> }
                </div>
              } @else {
                <mat-form-field>
                  <mat-label>{{ secretLabel(key) }}{{ s.requiredSecrets.includes(key) ? ' *' : '' }}</mat-label>
                  <input matInput [type]="reveal().has(key) ? 'text' : 'password'" [formControlName]="key" autocomplete="new-password" />
                  <button mat-icon-button matSuffix type="button" (click)="toggleReveal(key)" [attr.aria-label]="reveal().has(key) ? 'Hide' : 'Show'">
                    <mat-icon>{{ reveal().has(key) ? 'visibility_off' : 'visibility' }}</mat-icon>
                  </button>
                </mat-form-field>
              }
            }
          </div>

          <h3 class="adm-section-title">Sending</h3>
          <div class="adm-form-grid">
            <mat-form-field>
              <mat-label>Cost per message</mat-label>
              <input matInput type="number" min="0" step="0.01" formControlName="costPerMessage" />
              <mat-hint>Used for the composer's cost estimate</mat-hint>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Messages per second</mat-label>
              <input matInput type="number" min="0.1" max="100" step="0.5" formControlName="ratePerSecond" />
              <mat-hint>Stay within your provider's rate limit</mat-hint>
            </mat-form-field>
          </div>

          @if (config().callbackUrl) {
            <div class="callback">
              <mat-icon>webhook</mat-icon>
              <div class="callback__text">
                <strong>Delivery callback URL</strong>
                <span class="adm-mono">{{ config().callbackUrl }}</span>
                @if (config().verifyToken) { <span>Verify token: <span class="adm-mono">{{ config().verifyToken }}</span></span> }
                <span class="adm-muted small">{{ callbackHelp() }}</span>
              </div>
              <button mat-icon-button type="button" matTooltip="Copy URL" (click)="copy(config().callbackUrl!)"><mat-icon>content_copy</mat-icon></button>
            </div>
          }
        }

        @if (lastTest(); as t) {
          <p class="result" [class.is-ok]="t.ok" role="status">
            <mat-icon>{{ t.ok ? 'check_circle' : 'error' }}</mat-icon>
            <span>{{ t.detail }} @if (t.at) { <span class="adm-muted">· {{ t.at | date: 'd MMM, h:mm a' }}</span> }</span>
          </p>
        }

        @if (canEdit()) {
          <div class="actions">
            <div class="test">
              <mat-form-field class="test__to">
                <mat-label>{{ channel() === 'email' ? 'Send test to email' : 'Send test to number' }}</mat-label>
                <input matInput [formControl]="testTo" [placeholder]="channel() === 'email' ? 'you@example.com' : '+919876543210'" />
              </mat-form-field>
              <button mat-stroked-button type="button" [disabled]="busy() || !config().configured" (click)="test('connection')">
                <mat-icon>lan</mat-icon> Test connection
              </button>
              <button mat-stroked-button type="button" [disabled]="busy() || !config().configured" (click)="test('send')">
                <mat-icon>send</mat-icon> Send test
              </button>
            </div>
            <button mat-flat-button type="submit" [disabled]="busy()">
              @if (busy()) { <mat-progress-spinner diameter="18" mode="indeterminate" /> } Save {{ meta().label }} settings
            </button>
          </div>
        }
      </form>
    </div>
  `,
  styles: `
    .title { display: flex; gap: 12px; align-items: center; }
    .title p { margin: 2px 0 0; font-size: 13px; }
    .title__icon { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 12px; background: var(--adm-primary-soft); color: var(--adm-primary-strong); }
    .body { display: grid; gap: 12px; }
    .toggle { display: flex; align-items: center; min-height: 56px; }
    .small { font-size: 12.5px; margin: -6px 0 4px; }
    h3 { margin-top: 8px !important; }
    .secret { display: flex; align-items: center; gap: 12px; min-height: 56px; padding: 0 12px; border: 1px dashed var(--adm-border); border-radius: var(--adm-radius); }
    .secret__label { flex: 1; color: var(--adm-text-muted); font-weight: 550; }
    .secret__hint { letter-spacing: 0.08em; }
    .callback { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: var(--adm-radius); background: var(--adm-neutral-soft); }
    .callback > mat-icon { color: var(--adm-text-muted); }
    .callback__text { display: grid; gap: 2px; flex: 1; min-width: 0; overflow-wrap: anywhere; font-size: 13px; }
    .result { display: flex; gap: 8px; align-items: flex-start; margin: 0; padding: 10px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
    .result.is-ok { background: var(--adm-success-soft); }
    .result mat-icon { flex: none; }
    .actions { display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; align-items: center; padding-top: 12px; border-top: 1px solid var(--adm-border); }
    .test { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .test__to { width: 240px; }
    mat-progress-spinner { display: inline-block; margin-right: 6px; --mat-progress-spinner-active-indicator-color: currentColor; }
  `,
})
export class ChannelConfigForm {
  private readonly svc = inject(ChannelsService);
  private readonly notify = inject(NotifyService);
  private readonly clipboard = inject(Clipboard);

  readonly config = input.required<ChannelConfig>();
  readonly providers = input.required<Record<string, ProviderSpec>>();
  readonly canEdit = input(false);
  readonly saved = output<ChannelConfig>();

  protected readonly channel = computed<ChannelType>(() => this.config().channel);
  protected readonly meta = computed(() => CHANNEL_META[this.channel()]);
  protected readonly providerNames = computed(() => Object.keys(this.providers()));
  protected readonly provider = signal('');
  protected readonly spec = computed<ProviderSpec | null>(() => this.providers()[this.provider()] ?? null);
  protected readonly busy = signal(false);
  protected readonly replacing = signal(new Set<string>());
  protected readonly reveal = signal(new Set<string>());
  protected readonly lastTest = signal<ChannelTestResult | null>(null);

  protected readonly form = new FormGroup({
    provider: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    enabled: new FormControl(true, { nonNullable: true }),
    costPerMessage: new FormControl(0, { nonNullable: true, validators: [Validators.min(0)] }),
    ratePerSecond: new FormControl(5, { nonNullable: true, validators: [Validators.min(0.1), Validators.max(100)] }),
  });
  protected fields = new FormGroup<Record<string, FormControl<string | number>>>({});
  protected secretForm = new FormGroup<Record<string, FormControl<string>>>({});
  protected readonly testTo = new FormControl('', { nonNullable: true });

  constructor() {
    effect(() => {
      const c = this.config();
      untracked(() => {
        const provider = c.provider || this.providerNames()[0] || '';
        this.form.patchValue({ provider, enabled: c.provider ? c.enabled : true, costPerMessage: c.costPerMessage ?? 0, ratePerSecond: c.ratePerSecond ?? 5 });
        this.lastTest.set(c.lastTest ?? null);
        this.replacing.set(new Set());
        this.build(provider, c.provider === provider ? c.fields : {});
      });
    });
    this.form.controls.provider.valueChanges.subscribe((p) => {
      if (p && p !== this.provider()) this.build(p, p === this.config().provider ? this.config().fields : {});
    });
  }

  private build(provider: string, values: Record<string, string | number>): void {
    this.provider.set(provider);
    const spec = this.providers()[provider];
    const f: Record<string, FormControl<string | number>> = {};
    const sec: Record<string, FormControl<string>> = {};
    for (const key of spec?.fields ?? []) {
      const fallback = key === 'encryption' ? 'starttls' : key === 'port' ? 587 : key === 'apiVersion' ? 'v21.0' : '';
      f[key] = new FormControl<string | number>(values[key] ?? fallback, { nonNullable: true, validators: spec!.required.includes(key) ? [Validators.required] : [] });
    }
    for (const key of spec?.secrets ?? []) sec[key] = new FormControl('', { nonNullable: true });
    this.fields = new FormGroup(f);
    this.secretForm = new FormGroup(sec);
    if (!this.canEdit()) {
      this.fields.disable();
      this.secretForm.disable();
      this.form.disable();
    }
  }

  protected field(key: string) {
    return fieldDef(key);
  }
  protected providerLabel(p: string): string {
    return PROVIDER_LABELS[p] ?? p;
  }
  protected secretLabel(k: string): string {
    return SECRET_LABELS[k] ?? k;
  }
  protected callbackHelp(): string {
    switch (this.provider()) {
      case 'twilio': return 'Twilio calls this automatically for messages and calls sent from here.';
      case 'msg91': return 'Paste into MSG91 → Settings → Webhook (delivery reports). The token authenticates MSG91.';
      case 'meta': return 'Meta Developer app → WhatsApp → Configuration: callback URL and verify token; subscribe to “messages”.';
      default: return '';
    }
  }

  protected replace(key: string): void {
    this.replacing.update((s) => new Set(s).add(key));
  }
  protected toggleReveal(key: string): void {
    this.reveal.update((s) => {
      const n = new Set(s);
      if (n.has(key)) n.delete(key);
      else n.add(key);
      return n;
    });
  }
  protected copy(text: string): void {
    this.clipboard.copy(text);
    this.notify.info('Copied');
  }

  async save(): Promise<void> {
    const spec = this.spec();
    if (!spec) return;
    if (this.form.invalid || this.fields.invalid) {
      this.form.markAllAsTouched();
      this.fields.markAllAsTouched();
      return;
    }
    const secrets: Record<string, string> = {};
    for (const [k, v] of Object.entries(this.secretForm.getRawValue())) if (v) secrets[k] = v;
    const missing = spec.requiredSecrets.filter((k) => !secrets[k] && !(this.config().provider === this.provider() && this.config().secrets[k]));
    if (missing.length && this.form.controls.enabled.value) {
      this.notify.error(new Error(`Enter the ${missing.map((m) => this.secretLabel(m)).join(', ')}.`));
      return;
    }
    this.busy.set(true);
    try {
      const v = this.form.getRawValue();
      const out = await this.svc.save(this.channel(), { provider: v.provider, enabled: v.enabled, fields: this.fields.getRawValue(), secrets, costPerMessage: Number(v.costPerMessage) || 0, ratePerSecond: Number(v.ratePerSecond) || 5 });
      this.notify.success(`${this.meta().label} settings saved.`);
      this.saved.emit(out);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async test(action: 'connection' | 'send'): Promise<void> {
    this.busy.set(true);
    try {
      const r = await this.svc.test(this.channel(), action, this.testTo.value.trim());
      this.lastTest.set(r);
      if (r.ok) this.notify.success(r.detail);
    } catch (err) {
      this.lastTest.set({ ok: false, detail: err instanceof ApiError ? err.message : 'Test failed.' });
    } finally {
      this.busy.set(false);
    }
  }
}
