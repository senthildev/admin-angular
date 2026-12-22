import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatIcon } from '@angular/material/icon';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatProgressBar } from '@angular/material/progress-bar';
import { MatTab, MatTabGroup } from '@angular/material/tabs';
import { MatTooltip } from '@angular/material/tooltip';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { MoneyPipe } from '../payments/money.pipe';
import { STATUS_LABELS, Transaction } from '../payments/payments.api';
import { CurrentSubscription, HistoryEntry, INTERVALS, Interval, Invoice, Plan, SubscriptionApi } from './subscription.api';
import { launchCheckout } from './checkout-launcher';
import { PlanEditor } from './plan-editor';

const SUB_STATUS: Record<string, string> = {
  none: 'No plan', trialing: 'Trial', active: 'Active', past_due: 'Payment due', cancelled: 'Cancelled', expired: 'Expired',
};

/** Subscription & Billing: current plan, plan cards, checkout, history and invoices; plan management for admins. */
@Component({
  selector: 'adm-subscription-page',
  imports: [DatePipe, RouterLink, MatButton, MatIconButton, MatButtonToggle, MatButtonToggleGroup, MatIcon, MatMenu, MatMenuItem, MatMenuTrigger, MatProgressBar, MatTab, MatTabGroup, MatTooltip, PageHeader, StatusChip, StateView, MoneyPipe],
  templateUrl: './subscription-page.html',
  styleUrl: './subscription-page.scss',
})
export class SubscriptionPage {
  private readonly api = inject(SubscriptionApi);
  private readonly dialog = inject(MatDialog);
  private readonly confirm = inject(ConfirmService);
  private readonly notify = inject(NotifyService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);

  protected readonly intervals = INTERVALS;
  protected readonly interval = signal<Interval>('monthly');
  protected readonly current = signal<CurrentSubscription | null>(null);
  protected readonly plans = signal<Plan[]>([]);
  protected readonly allPlans = signal<Plan[]>([]);
  protected readonly history = signal<HistoryEntry[]>([]);
  protected readonly payments = signal<Transaction[]>([]);
  protected readonly invoices = signal<Invoice[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly busy = signal('');
  /** After returning from (or closing) a checkout: waiting for the gateway's webhook. */
  protected readonly awaiting = signal(false);

  protected readonly sub = computed(() => this.current()?.subscription ?? { status: 'none' as const });
  protected readonly hasPlan = computed(() => ['active', 'trialing', 'past_due'].includes(this.sub().status));
  protected readonly currentPlan = computed(() => this.current()?.plan ?? null);
  protected readonly canManage = computed(() => this.auth.can('subscription.manage_settings'));
  protected readonly canBuy = computed(() => this.auth.can('subscription.edit'));
  /** Union of features across plans, for the comparison table. */
  protected readonly featureRows = computed(() => [...new Set(this.plans().flatMap((p) => p.features))]);
  private pollTimer: ReturnType<typeof setInterval> | null = null;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.stopPolling());
    void this.load().then(() => {
      if (this.route.snapshot.queryParamMap.get('checkout') === 'return') this.startPolling();
      if (this.route.snapshot.queryParamMap.get('checkout') === 'cancelled') this.notify.info('Checkout cancelled. Nothing was charged.');
      if (this.route.snapshot.queryParamMap.has('checkout')) void this.router.navigate([], { queryParams: {}, replaceUrl: true });
    });
  }

  async load(): Promise<void> {
    this.error.set('');
    try {
      const [current, plans, hist] = await Promise.all([this.api.current(), this.api.plans(), this.api.history()]);
      this.current.set(current);
      this.plans.set(plans);
      this.history.set(hist.history);
      this.payments.set(hist.payments);
      this.invoices.set(hist.invoices);
      if (current.subscription.interval) this.interval.set(current.subscription.interval);
      if (this.canManage()) this.allPlans.set(await this.api.plans(true));
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Billing details could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  protected price(p: Plan): number | null {
    return p.prices[this.interval()] ?? null;
  }

  protected per(): string {
    return INTERVALS.find((i) => i.id === this.interval())!.per;
  }

  protected intervalLabel(i?: string): string {
    return INTERVALS.find((x) => x.id === i)?.label ?? '';
  }

  protected subStatus(s: string): string {
    return SUB_STATUS[s] ?? s;
  }

  protected statusLabel(s: string): string {
    return STATUS_LABELS[s] ?? s;
  }

  /** Upgrade / Downgrade / Renew / Subscribe, compared by monthly-equivalent price. */
  protected action(p: Plan): string {
    const s = this.sub();
    if (!this.hasPlan()) return 'Choose plan';
    if (p.id === s.planId) return s.interval === this.interval() ? 'Renew' : `Switch to ${this.intervalLabel(this.interval()).toLowerCase()}`;
    const cur = this.currentPlan();
    const curPrice = cur?.prices[s.interval ?? 'monthly'] ?? 0;
    return (this.price(p) ?? 0) / divisor(this.interval()) >= curPrice / divisor(s.interval ?? 'monthly') ? 'Upgrade' : 'Downgrade';
  }

  protected usagePercent(used: number, limit: number | null | undefined): number {
    return limit ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  }

  async buy(p: Plan, gateway: string): Promise<void> {
    if (this.hasPlan() && p.id !== this.sub().planId) {
      const verb = this.action(p).toLowerCase();
      const ok = await this.confirm.ask({
        title: `${this.action(p)} to ${p.name}?`,
        message: `Your new ${this.intervalLabel(this.interval()).toLowerCase()} period starts when the payment is confirmed. The remaining time on your current plan isn't prorated.`,
        confirmLabel: `Continue to ${verb}`,
      });
      if (!ok.confirmed) return;
    }
    this.busy.set(p.id);
    try {
      const checkout = await this.api.checkout(p.id, this.interval(), gateway);
      await launchCheckout(checkout, (paid) => {
        if (paid) this.startPolling();
        else this.notify.info('Checkout closed. Nothing was charged.');
      });
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set('');
    }
  }

  async toggleCancel(cancel: boolean): Promise<void> {
    if (cancel) {
      const ok = await this.confirm.ask({
        title: 'Cancel subscription?',
        message: `Your plan stays active until ${this.sub().renewsAt ? new Date(this.sub().renewsAt!).toLocaleDateString() : 'the end of the period'} and then ends. You can resume any time before that.`,
        confirmLabel: 'Cancel at period end',
        danger: true,
      });
      if (!ok.confirmed) return;
    }
    this.busy.set('cancel');
    try {
      this.current.set(await this.api.cancel(cancel));
      this.notify.success(cancel ? 'Your subscription will end at the end of this period.' : 'Your subscription will renew.');
      void this.refreshHistory();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set('');
    }
  }

  async openInvoice(inv: Invoice): Promise<void> {
    try {
      const blob = await this.api.invoice(inv.id);
      const url = URL.createObjectURL(new Blob([blob], { type: 'text/html' }));
      const w = window.open(url, '_blank', 'noopener');
      if (!w) this.notify.info('Allow pop-ups to view the invoice.');
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      this.notify.error(err);
    }
  }

  editPlan(plan: Plan | null): void {
    this.dialog.open(PlanEditor, { data: plan, width: '680px', maxWidth: 'calc(100vw - 32px)' }).afterClosed().subscribe((saved) => {
      if (saved) {
        this.notify.success('Plan saved.');
        void this.load();
      }
    });
  }

  async deletePlan(plan: Plan): Promise<void> {
    const ok = await this.confirm.ask({ title: `Delete ${plan.name}?`, message: 'This removes the plan permanently. Deactivate it instead to keep its history.', confirmLabel: 'Delete', danger: true });
    if (!ok.confirmed) return;
    try {
      await this.api.deletePlan(plan.id);
      this.notify.success('Plan deleted.');
      void this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  private async refreshHistory(): Promise<void> {
    const hist = await this.api.history();
    this.history.set(hist.history);
    this.payments.set(hist.payments);
    this.invoices.set(hist.invoices);
  }

  /** Polls for up to 2 minutes until the verified webhook activates or changes the plan. */
  private startPolling(): void {
    this.stopPolling();
    this.awaiting.set(true);
    const before = this.sub().renewsAt ?? '';
    const started = Date.now();
    this.pollTimer = setInterval(async () => {
      try {
        const cur = await this.api.current();
        if (cur.subscription.renewsAt && cur.subscription.renewsAt !== before) {
          this.current.set(cur);
          this.stopPolling();
          this.notify.success('Payment confirmed. Your plan is active.');
          void this.refreshHistory();
          return;
        }
      } catch {
        /* keep waiting */
      }
      if (Date.now() - started > 120_000) {
        this.stopPolling();
        this.notify.info('Still waiting for the gateway. Your plan activates as soon as the payment is confirmed.');
      }
    }, 4000);
  }

  private stopPolling(): void {
    if (this.pollTimer) clearInterval(this.pollTimer);
    this.pollTimer = null;
    this.awaiting.set(false);
  }
}

function divisor(i: Interval): number {
  return i === 'annual' ? 12 : i === 'half_yearly' ? 6 : 1;
}
