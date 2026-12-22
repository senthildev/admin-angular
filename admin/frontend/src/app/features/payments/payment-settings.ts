import { Component, inject, signal } from '@angular/core';
import { DatePipe, KeyValuePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Clipboard } from '@angular/cdk/clipboard';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatFormField, MatHint, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatOption, MatSelect } from '@angular/material/select';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatTooltip } from '@angular/material/tooltip';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { GatewayId, GatewaySettings, PaymentsApi } from './payments.api';

interface Draft {
  mode: 'test' | 'live';
  public: Record<string, string>;
  secrets: Record<string, string>;
  currencies: string[];
  defaultCurrency: string;
}

const STATUS_TEXT: Record<GatewaySettings['status'], string> = {
  unconfigured: 'Not configured', incomplete: 'Incomplete', configured: 'Configured · disabled', enabled: 'Enabled',
};
const DOCS: Record<GatewayId, string> = {
  razorpay: 'https://dashboard.razorpay.com/app/website-app-settings/api-keys',
  paytm: 'https://dashboard.paytm.com/next/apikeys',
  phonepe: 'https://business.phonepe.com/developer-settings',
  stripe: 'https://dashboard.stripe.com/apikeys',
};

/** One card per gateway: credentials (secrets are write-only), mode, currencies, webhook URL and a connection test. */
@Component({
  selector: 'adm-payment-settings',
  imports: [DatePipe, KeyValuePipe, FormsModule, MatButton, MatIconButton, MatButtonToggle, MatButtonToggleGroup, MatFormField, MatHint, MatLabel, MatInput, MatIcon, MatOption, MatSelect, MatSlideToggle, MatTooltip, MatProgressSpinner, PageHeader, StatusChip, StateView],
  template: `
    <adm-page-header title="Payment settings" subtitle="Credentials are encrypted on the server and never sent back to the browser." />

    @if (loading()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" /></div>
    } @else {
      <div class="grid">
        @for (g of gateways(); track g.gateway) {
          <section class="adm-card gw" [attr.aria-labelledby]="'gw-' + g.gateway">
            <header class="adm-card__head">
              <div class="title">
                <span class="logo" [attr.data-gw]="g.gateway" aria-hidden="true">{{ g.label.charAt(0) }}</span>
                <div>
                  <h2 [id]="'gw-' + g.gateway">{{ g.label }}</h2>
                  <adm-status-chip [status]="g.status === 'enabled' ? 'enabled' : g.status === 'configured' ? 'disabled' : g.status === 'incomplete' ? 'pending' : 'unconfigured'" [label]="statusText(g)" />
                </div>
              </div>
              <mat-slide-toggle [checked]="g.enabled" [disabled]="busy() === g.gateway" (change)="toggle(g, $event.checked)"
                [attr.aria-label]="'Enable ' + g.label">{{ g.enabled ? 'On' : 'Off' }}</mat-slide-toggle>
            </header>
            <div class="adm-card__body body">
              <div class="adm-row">
                <span class="label">Mode</span>
                <mat-button-toggle-group [(ngModel)]="drafts[g.gateway].mode" [attr.aria-label]="g.label + ' mode'" hideSingleSelectionIndicator>
                  <mat-button-toggle value="test">Test</mat-button-toggle>
                  <mat-button-toggle value="live">Live</mat-button-toggle>
                </mat-button-toggle-group>
                @if (drafts[g.gateway].mode === 'live') { <adm-status-chip status="live" label="Real payments" /> }
              </div>

              <div class="adm-form-grid">
                @for (f of g.fields.public | keyvalue: keepOrder; track f.key) {
                  <mat-form-field>
                    <mat-label>{{ f.value }}</mat-label>
                    <input matInput [(ngModel)]="drafts[g.gateway].public[f.key]" [name]="g.gateway + f.key" autocomplete="off" spellcheck="false" />
                  </mat-form-field>
                }
                @for (f of g.fields.secrets | keyvalue: keepOrder; track f.key) {
                  <mat-form-field>
                    <mat-label>{{ f.value }}</mat-label>
                    <input matInput type="password" [(ngModel)]="drafts[g.gateway].secrets[f.key]" [name]="g.gateway + f.key"
                      autocomplete="new-password" [placeholder]="g.secrets[f.key].set ? g.secrets[f.key].hint : ''" />
                    <mat-hint>{{ g.secrets[f.key].set ? 'Saved (' + g.secrets[f.key].hint + '). Leave blank to keep.' : 'Not set' }}</mat-hint>
                  </mat-form-field>
                }
                <mat-form-field>
                  <mat-label>Currencies</mat-label>
                  <mat-select multiple [(ngModel)]="drafts[g.gateway].currencies">
                    @for (c of g.supportedCurrencies; track c) { <mat-option [value]="c">{{ c }}</mat-option> }
                  </mat-select>
                </mat-form-field>
                <mat-form-field>
                  <mat-label>Default currency</mat-label>
                  <mat-select [(ngModel)]="drafts[g.gateway].defaultCurrency">
                    @for (c of drafts[g.gateway].currencies; track c) { <mat-option [value]="c">{{ c }}</mat-option> }
                  </mat-select>
                </mat-form-field>
              </div>

              <div class="webhook">
                <span class="label">Webhook URL</span>
                <code>{{ g.webhookUrl }}</code>
                <button mat-icon-button type="button" (click)="copy(g.webhookUrl)" matTooltip="Copy" aria-label="Copy webhook URL"><mat-icon>content_copy</mat-icon></button>
              </div>
              <p class="adm-muted small">Add this URL in the {{ g.label }} dashboard{{ webhookHint(g.gateway) }}.
                <a [href]="docs(g.gateway)" target="_blank" rel="noopener noreferrer">Open {{ g.label }} dashboard</a></p>

              @if (g.lastTest) {
                <p class="test" [class.is-ok]="g.lastTest.ok" role="status">
                  <mat-icon>{{ g.lastTest.ok ? 'check_circle' : 'error' }}</mat-icon>
                  {{ g.lastTest.message }} <span class="adm-muted">· {{ g.lastTest.at | date: 'd MMM, h:mm a' }}</span>
                </p>
              }

              <div class="adm-actions">
                <span [matTooltip]="g.testable ? '' : 'Connection test unavailable for ' + g.label">
                  <button mat-stroked-button type="button" (click)="test(g)" [disabled]="!g.testable || busy() === g.gateway || g.status === 'unconfigured'">
                    <mat-icon>wifi_tethering</mat-icon> Test connection
                  </button>
                </span>
                <button mat-flat-button type="button" (click)="save(g)" [disabled]="busy() === g.gateway">
                  @if (busy() === g.gateway) { <mat-progress-spinner diameter="18" mode="indeterminate" /> }
                  Save
                </button>
              </div>
            </div>
          </section>
        }
      </div>
    }
  `,
  styles: `
    .grid { display: grid; gap: var(--adm-gap); grid-template-columns: minmax(0, 1fr); }
    @media (min-width: 1200px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
    .title { display: flex; align-items: center; gap: 12px; }
    .title h2 { margin: 0 0 4px; }
    .logo { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 12px; font-weight: 800; color: #fff; background: var(--adm-secondary); }
    .logo[data-gw='razorpay'] { background: #0c2451; }
    .logo[data-gw='paytm'] { background: #00baf2; color: #002e6e; }
    .logo[data-gw='phonepe'] { background: #5f259f; }
    .logo[data-gw='stripe'] { background: #635bff; }
    .body { display: grid; gap: 12px; }
    .label { font-weight: 600; font-size: 13px; color: var(--adm-text-muted); }
    .webhook { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 12px; border-radius: var(--adm-radius); background: var(--adm-neutral-soft); }
    .webhook code { flex: 1 1 220px; min-width: 0; overflow-wrap: anywhere; font-family: var(--adm-mono); font-size: 12.5px; }
    .small { font-size: 12.5px; margin: 0; }
    .test { display: flex; align-items: center; gap: 8px; margin: 0; padding: 8px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
    .test.is-ok { background: var(--adm-success-soft); }
    .test mat-icon { font-size: 18px; width: 18px; height: 18px; }
    mat-progress-spinner { display: inline-block; margin-right: 6px; --mat-progress-spinner-active-indicator-color: currentColor; }
  `,
})
export class PaymentSettingsPage {
  private readonly api = inject(PaymentsApi);
  private readonly notify = inject(NotifyService);
  private readonly clipboard = inject(Clipboard);
  protected readonly gateways = signal<GatewaySettings[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly busy = signal<GatewayId | null>(null);
  protected drafts = {} as Record<GatewayId, Draft>;
  protected readonly keepOrder = () => 0;

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const items = await this.api.gateways();
      this.drafts = Object.fromEntries(items.map((g) => [g.gateway, this.draftFrom(g)])) as Record<GatewayId, Draft>;
      this.gateways.set(items);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Payment settings could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  private draftFrom(g: GatewaySettings): Draft {
    return { mode: g.mode, public: { ...g.public }, secrets: Object.fromEntries(Object.keys(g.fields.secrets).map((k) => [k, ''])),
      currencies: [...g.currencies], defaultCurrency: g.defaultCurrency };
  }

  private replace(updated: GatewaySettings): void {
    this.gateways.update((list) => list.map((g) => (g.gateway === updated.gateway ? updated : g)));
    this.drafts[updated.gateway] = this.draftFrom(updated);
  }

  protected async save(g: GatewaySettings): Promise<void> {
    const d = this.drafts[g.gateway];
    this.busy.set(g.gateway);
    try {
      const secrets = Object.fromEntries(Object.entries(d.secrets).filter(([, v]) => v.trim()));
      this.replace(await this.api.saveGateway(g.gateway, { mode: d.mode, public: d.public, secrets, currencies: d.currencies, defaultCurrency: d.defaultCurrency }));
      this.notify.success(`${g.label} settings saved.`);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(null);
    }
  }

  protected async toggle(g: GatewaySettings, enabled: boolean): Promise<void> {
    this.busy.set(g.gateway);
    try {
      this.replace(await this.api.saveGateway(g.gateway, { enabled }));
      this.notify.success(`${g.label} ${enabled ? 'enabled' : 'disabled'}.`);
    } catch (err) {
      this.notify.error(err);
      this.gateways.update((list) => [...list]); // re-render the toggle in its saved state
    } finally {
      this.busy.set(null);
    }
  }

  protected async test(g: GatewaySettings): Promise<void> {
    this.busy.set(g.gateway);
    try {
      const r = await this.api.testGateway(g.gateway);
      if (r.ok) this.notify.success(r.message);
      else this.notify.error(new Error(r.message));
      await this.load();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(null);
    }
  }

  protected copy(text: string): void {
    this.clipboard.copy(text);
    this.notify.info('Webhook URL copied.');
  }

  protected statusText(g: GatewaySettings): string {
    return STATUS_TEXT[g.status];
  }

  protected docs(g: GatewayId): string {
    return DOCS[g];
  }

  protected webhookHint(g: GatewayId): string {
    return ({
      razorpay: ' (events: payment.captured, payment.failed, refund.processed, refund.failed) and copy its secret into Webhook secret',
      stripe: ' (events: checkout.session.completed, checkout.session.async_payment_succeeded/failed, charge.refunded) and copy the signing secret',
      phonepe: ' with the same webhook username and password entered here',
      paytm: ' as the payment and refund notification URL',
    } as Record<GatewayId, string>)[g];
  }
}
