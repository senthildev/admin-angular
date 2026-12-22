import { Component, computed, inject, input, signal, effect } from '@angular/core';
import { DatePipe, JsonPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIcon } from '@angular/material/icon';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { GATEWAY_LABELS, PaymentsApi, STATUS_LABELS, TransactionDetail } from './payments.api';
import { MoneyPipe } from './money.pipe';
import { RefundDialog } from './refund-dialog';

const KIND_ICON: Record<string, string> = {
  created: 'add_shopping_cart', order: 'receipt', pending: 'hourglass_top', captured: 'check_circle', failed: 'cancel',
  refund_requested: 'undo', refund: 'currency_exchange', refund_failed: 'error', review: 'report', error: 'error', event: 'notes',
};

@Component({
  selector: 'adm-transaction-detail',
  imports: [DatePipe, JsonPipe, RouterLink, MatButton, MatIcon, PageHeader, StatusChip, StateView, MoneyPipe],
  template: `
    @if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Back to transactions" (action)="back()" /></div>
    } @else if (!tx()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else {
      @let t = tx()!;
      <adm-page-header [title]="(t.amount | money: t.currency)" [subtitle]="t.description || 'Transaction ' + t.id">
        <div actions>
          <a mat-stroked-button routerLink="/payments/transactions"><mat-icon>arrow_back</mat-icon> All transactions</a>
          @if (canRefund()) {
            <button mat-flat-button type="button" class="danger" (click)="refund()"><mat-icon>undo</mat-icon> Refund</button>
          }
        </div>
      </adm-page-header>

      @if (t.flags.length) {
        <div class="adm-card warn" role="alert"><mat-icon>report</mat-icon>
          <span>The gateway reported a different amount or currency than this order. Review it at {{ gatewayLabel(t.gateway) }} before fulfilling.</span></div>
      }

      <div class="adm-grid adm-grid--3-1">
        <section class="adm-card">
          <div class="adm-card__head"><h2>Summary</h2><adm-status-chip [status]="t.status" [label]="statusLabel(t.status)" /></div>
          <dl class="adm-card__body facts">
            <div><dt>Transaction ID</dt><dd class="adm-mono">{{ t.id }}</dd></div>
            <div><dt>Order ID</dt><dd class="adm-mono">{{ t.orderId || '—' }}</dd></div>
            <div><dt>Gateway payment ID</dt><dd class="adm-mono">{{ t.providerPaymentId || '—' }}</dd></div>
            <div><dt>Gateway</dt><dd>{{ gatewayLabel(t.gateway) }} · {{ t.mode }} mode</dd></div>
            <div><dt>Amount</dt><dd>{{ t.amount | money: t.currency }}</dd></div>
            <div><dt>Captured</dt><dd>{{ t.capturedAmount ? (t.capturedAmount | money: t.currency) : '—' }}</dd></div>
            <div><dt>Refunded</dt><dd>{{ t.refundedAmount ? (t.refundedAmount | money: t.currency) : '—' }} @if (t.refundStatus !== 'none') { ({{ t.refundStatus }}) }</dd></div>
            <div><dt>Method</dt><dd>{{ t.method || '—' }}</dd></div>
            <div><dt>Purpose</dt><dd>{{ t.purpose }}</dd></div>
            <div><dt>User</dt><dd>{{ t.user.name || '—' }} <span class="adm-muted">{{ t.user.email }}</span></dd></div>
            <div><dt>Created</dt><dd>{{ t.createdAt | date: 'd MMM y, h:mm:ss a' }}</dd></div>
            @if (t.capturedAt) { <div><dt>Captured at</dt><dd>{{ t.capturedAt | date: 'd MMM y, h:mm:ss a' }}</dd></div> }
          </dl>
        </section>

        <section class="adm-card">
          <div class="adm-card__head"><h2>Timeline</h2></div>
          <ol class="timeline adm-card__body">
            @for (e of reversedTimeline(); track $index) {
              <li [attr.data-kind]="e.kind">
                <mat-icon>{{ icon(e.kind) }}</mat-icon>
                <div><strong>{{ e.message }}</strong><span class="adm-muted">{{ e.at | date: 'd MMM, h:mm:ss a' }}</span></div>
              </li>
            }
          </ol>
        </section>
      </div>

      <section class="adm-card">
        <div class="adm-card__head"><h2>Refunds</h2></div>
        @if (!t.refunds.length) {
          <adm-state title="No refunds" icon="undo" />
        } @else {
          <div class="adm-table-wrap"><table class="list">
            <thead><tr><th>Refund</th><th>Amount</th><th>Status</th><th>Reason</th><th>Requested</th></tr></thead>
            <tbody>
              @for (r of t.refunds; track r.id) {
                <tr><td class="adm-mono">{{ r.providerRefundId || r.id }}</td><td>{{ r.amount | money: t.currency }}</td>
                  <td><adm-status-chip [status]="r.status === 'processed' ? 'refunded' : r.status" [label]="r.status" /></td>
                  <td>{{ r.reason || '—' }}</td><td>{{ r.requestedAt | date: 'd MMM, h:mm a' }} @if (r.requestedBy) { <span class="adm-muted">· {{ r.requestedBy }}</span> }</td></tr>
              }
            </tbody>
          </table></div>
        }
      </section>

      <div class="adm-grid adm-grid--2">
        <section class="adm-card">
          <div class="adm-card__head"><h2>Verified webhook events</h2></div>
          @if (!t.webhookEvents.length) {
            <adm-state title="No webhook events yet" message="The gateway hasn't confirmed this payment yet." icon="webhook" />
          } @else {
            <div class="adm-table-wrap"><table class="list">
              <thead><tr><th>Event</th><th>Outcome</th><th>Received</th></tr></thead>
              <tbody>@for (e of t.webhookEvents; track e.id) {
                <tr><td><span class="adm-mono">{{ e.type }}</span><span class="sub adm-mono">{{ e.eventId }}</span></td><td>{{ e.outcome }}</td><td>{{ e.createdAt | date: 'd MMM, h:mm:ss a' }}</td></tr>
              }</tbody>
            </table></div>
          }
        </section>
        <section class="adm-card">
          <div class="adm-card__head"><h2>Audit</h2></div>
          @if (!t.audit.length) {
            <adm-state title="No admin actions" icon="history" />
          } @else {
            <ul class="audit adm-card__body">@for (a of t.audit; track $index) {
              <li><strong>{{ a.summary }}</strong><span class="adm-muted">{{ a.actorEmail }} · {{ a.createdAt | date: 'd MMM, h:mm a' }}</span></li>
            }</ul>
          }
        </section>
      </div>

      @if (hasMetadata()) {
        <details class="adm-card meta"><summary>Metadata</summary><pre>{{ t.metadata | json }}</pre></details>
      }
    }
  `,
  styles: `
    .warn { display: flex; gap: 10px; align-items: center; padding: 12px 16px; background: var(--adm-error-soft); }
    .warn mat-icon { color: var(--adm-error); }
    .facts { display: grid; gap: 12px 24px; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); margin: 0; }
    .facts dt { font-size: 12px; color: var(--adm-text-muted); }
    .facts dd { margin: 2px 0 0; font-weight: 550; overflow-wrap: anywhere; }
    .timeline { list-style: none; margin: 0; display: grid; gap: 14px; }
    .timeline li { display: flex; gap: 10px; }
    .timeline li div { display: grid; }
    .timeline mat-icon { color: var(--adm-text-muted); flex: none; }
    .timeline [data-kind='captured'] mat-icon, .timeline [data-kind='refund'] mat-icon { color: var(--adm-success); }
    .timeline [data-kind='failed'] mat-icon, .timeline [data-kind='review'] mat-icon, .timeline [data-kind='refund_failed'] mat-icon { color: var(--adm-error); }
    .list { width: 100%; border-collapse: collapse; }
    .list th { text-align: left; font-size: 12px; color: var(--adm-text-muted); text-transform: uppercase; letter-spacing: 0.04em; padding: 10px 20px; border-bottom: 1px solid var(--adm-border); }
    .list td { padding: 10px 20px; border-bottom: 1px solid var(--adm-border); }
    .sub { display: block; font-size: 11.5px; color: var(--adm-text-muted); }
    .audit { list-style: none; margin: 0; display: grid; gap: 10px; }
    .audit li { display: grid; }
    .meta { padding: 16px 20px; }
    .meta pre { overflow-x: auto; font-size: 12px; }
    .danger { --mat-button-filled-container-color: var(--adm-error); --mat-button-filled-label-text-color: #fff; }
  `,
})
export class TransactionDetailPage {
  /** Route parameter (component input binding). */
  readonly id = input.required<string>();
  private readonly api = inject(PaymentsApi);
  private readonly dialog = inject(MatDialog);
  private readonly notify = inject(NotifyService);
  private readonly auth = inject(AuthService);
  protected readonly tx = signal<TransactionDetail | null>(null);
  protected readonly error = signal('');

  protected readonly reversedTimeline = computed(() => [...(this.tx()?.timeline ?? [])].reverse());
  protected readonly canRefund = computed(() => this.auth.can('payment.edit') && ['captured', 'partially_refunded'].includes(this.tx()?.status ?? ''));
  protected readonly hasMetadata = computed(() => Object.keys(this.tx()?.metadata ?? {}).length > 0);

  constructor() {
    effect(() => void this.load(this.id()));
  }

  async load(id: string): Promise<void> {
    this.error.set('');
    try {
      this.tx.set(await this.api.transaction(id));
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'This transaction could not be loaded.');
    }
  }

  protected refund(): void {
    this.dialog.open(RefundDialog, { data: this.tx(), width: '460px', maxWidth: 'calc(100vw - 32px)' }).afterClosed().subscribe((ok) => {
      if (ok) {
        this.notify.success('Refund requested. It completes when the gateway confirms it.');
        void this.load(this.id());
      }
    });
  }

  protected back(): void {
    history.back();
  }

  protected icon(kind: string): string {
    return KIND_ICON[kind] ?? 'radio_button_checked';
  }

  protected gatewayLabel(g: string): string {
    return GATEWAY_LABELS[g as keyof typeof GATEWAY_LABELS] ?? g;
  }

  protected statusLabel(s: string): string {
    return STATUS_LABELS[s] ?? s;
  }
}
