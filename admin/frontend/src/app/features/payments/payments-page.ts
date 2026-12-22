import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatIcon } from '@angular/material/icon';
import { PageHeader } from '../../shared/components/page-header';
import { StatCard } from '../../shared/components/stat-card';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { Chart } from '../../shared/components/chart';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { GATEWAY_LABELS, PaymentSummary, PaymentsApi, STATUS_LABELS, money } from './payments.api';
import { MoneyPipe } from './money.pipe';

/** Payment overview: totals, revenue chart and the latest transactions. */
@Component({
  selector: 'adm-payments-page',
  imports: [DatePipe, RouterLink, MatButton, MatButtonToggle, MatButtonToggleGroup, MatIcon, PageHeader, StatCard, StatusChip, StateView, Chart, MoneyPipe],
  template: `
    <adm-page-header title="Payment" subtitle="Revenue, gateways and transactions across Razorpay, Paytm, PhonePe and Stripe.">
      <div actions>
        @if (auth.can('payment.manage_settings')) {
          <a mat-stroked-button routerLink="settings"><mat-icon>tune</mat-icon> Payment settings</a>
        }
        <a mat-flat-button routerLink="transactions"><mat-icon>receipt_long</mat-icon> Transactions</a>
      </div>
    </adm-page-header>

    @if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" /></div>
    } @else {
      @if (summary() && !summary()!.gatewaysEnabled.length) {
        <div class="adm-card notice" role="note">
          <mat-icon>info</mat-icon>
          <div>
            <strong>No payment gateway is enabled yet.</strong>
            <p>Add your Razorpay, Paytm, PhonePe or Stripe credentials to start accepting payments.</p>
          </div>
          @if (auth.can('payment.manage_settings')) { <a mat-flat-button routerLink="settings">Set up a gateway</a> }
        </div>
      }

      <div class="adm-row">
        <span class="adm-muted">Showing the last</span>
        <mat-button-toggle-group [value]="days()" (change)="setDays($event.value)" aria-label="Period" hideSingleSelectionIndicator>
          <mat-button-toggle [value]="7">7 days</mat-button-toggle>
          <mat-button-toggle [value]="30">30 days</mat-button-toggle>
          <mat-button-toggle [value]="90">90 days</mat-button-toggle>
        </mat-button-toggle-group>
      </div>

      <div class="adm-grid adm-grid--stats">
        <adm-stat-card label="Revenue" icon="payments" tone="success" [loading]="!summary()" [value]="revenueMajor()"
          [hint]="summary() ? 'Captured, in ' + summary()!.currency : ''" />
        <adm-stat-card label="Transactions" icon="receipt_long" [loading]="!summary()" [value]="summary()?.transactions" />
        <adm-stat-card label="Success rate" icon="verified" tone="accent" suffix="%" [loading]="!summary()" [value]="summary()?.successRate"
          unavailable="No transactions yet" />
        <adm-stat-card label="Refunded" icon="undo" tone="warning" [loading]="!summary()" [value]="refundedMajor()"
          [hint]="summary() ? 'In ' + summary()!.currency : ''" />
      </div>

      <div class="adm-grid adm-grid--3-1">
        <section class="adm-card">
          <div class="adm-card__head"><h2>Captured revenue per day</h2><span class="adm-muted">{{ summary()?.currency }}</span></div>
          <div class="adm-card__body">
            @if (summary()) {
              <adm-chart type="bar" [labels]="chartLabels()" [series]="[{ label: 'Revenue', data: chartValues() }]" ariaLabel="Captured revenue per day" />
            } @else { <adm-state kind="loading" /> }
          </div>
        </section>
        <section class="adm-card">
          <div class="adm-card__head"><h2>By status</h2></div>
          <div class="adm-card__body">
            @if (statusLabels().length) {
              <adm-chart type="doughnut" [labels]="statusLabels()" [series]="[{ label: 'Transactions', data: statusValues() }]" ariaLabel="Transactions by status" />
            } @else if (summary()) {
              <adm-state title="No transactions yet" icon="donut_large" />
            } @else { <adm-state kind="loading" /> }
          </div>
        </section>
      </div>

      <section class="adm-card">
        <div class="adm-card__head"><h2>Recent transactions</h2><a mat-button routerLink="transactions">View all</a></div>
        @if (!summary()) {
          <adm-state kind="loading" />
        } @else if (!summary()!.recent.length) {
          <adm-state title="No transactions yet" message="Payments appear here as soon as a checkout starts." icon="receipt_long" />
        } @else {
          <div class="adm-table-wrap">
            <table class="tx">
              <thead><tr><th>Transaction</th><th>User</th><th>Gateway</th><th class="r">Amount</th><th>Status</th><th>Date</th></tr></thead>
              <tbody>
                @for (t of summary()!.recent; track t.id) {
                  <tr tabindex="0" (click)="open(t.id)" (keydown.enter)="open(t.id)">
                    <td><span class="adm-mono">{{ t.id }}</span><span class="sub">{{ t.description }}</span></td>
                    <td>{{ t.user.name || t.user.email || '—' }}</td>
                    <td>{{ gatewayLabel(t.gateway) }}</td>
                    <td class="r">{{ t.amount | money: t.currency }}</td>
                    <td><adm-status-chip [status]="t.status" [label]="statusLabel(t.status)" /></td>
                    <td>{{ t.createdAt | date: 'd MMM, h:mm a' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>
    }
  `,
  styles: `
    .notice { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 16px; padding: 16px 20px; }
    .notice > mat-icon { color: var(--adm-primary); }
    .notice div { flex: 1 1 280px; }
    .notice p { margin: 2px 0 0; color: var(--adm-text-muted); }
    .tx { width: 100%; border-collapse: collapse; }
    .tx th { text-align: left; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: var(--adm-text-muted); padding: 10px 20px; border-bottom: 1px solid var(--adm-border); }
    .tx td { padding: 12px 20px; border-bottom: 1px solid var(--adm-border); vertical-align: middle; }
    .tx tbody tr { cursor: pointer; }
    .tx tbody tr:hover, .tx tbody tr:focus-visible { background: var(--adm-hover); }
    .tx .r { text-align: right; white-space: nowrap; }
    .sub { display: block; font-size: 12px; color: var(--adm-text-muted); }
  `,
})
export class PaymentsPage {
  private readonly api = inject(PaymentsApi);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);
  protected readonly summary = signal<PaymentSummary | null>(null);
  protected readonly error = signal('');
  protected readonly days = signal(30);

  protected readonly revenueMajor = computed(() => {
    const s = this.summary();
    return s ? Math.round((s.revenue[s.currency] ?? 0) / 100) : null;
  });
  protected readonly refundedMajor = computed(() => {
    const s = this.summary();
    return s ? Math.round((s.refunded[s.currency] ?? 0) / 100) : null;
  });
  protected readonly chartLabels = computed(() => (this.summary()?.series.labels ?? []).map((d) => new Date(d).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })));
  protected readonly chartValues = computed(() => (this.summary()?.series.values ?? []).map((v) => v / 100));
  private readonly statusEntries = computed(() => Object.entries(this.summary()?.byStatus ?? {}).filter(([, n]) => (n ?? 0) > 0));
  protected readonly statusLabels = computed(() => this.statusEntries().map(([s]) => STATUS_LABELS[s] ?? s));
  protected readonly statusValues = computed(() => this.statusEntries().map(([, n]) => n ?? 0));

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.error.set('');
    this.summary.set(null);
    try {
      this.summary.set(await this.api.summary(this.days()));
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Payments could not be loaded.');
    }
  }

  protected setDays(d: number): void {
    this.days.set(d);
    void this.load();
  }

  protected open(id: string): void {
    void this.router.navigate(['/payments/transactions', id]);
  }

  protected gatewayLabel(g: string): string {
    return GATEWAY_LABELS[g as keyof typeof GATEWAY_LABELS] ?? g;
  }

  protected statusLabel(s: string): string {
    return STATUS_LABELS[s] ?? s;
  }

  protected readonly money = money;
}
