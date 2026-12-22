import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { Transaction } from '../payments/payments.api';

export type Interval = 'monthly' | 'half_yearly' | 'annual';

export interface Plan {
  id: string;
  name: string;
  description: string;
  currency: string;
  prices: Partial<Record<Interval, number>>;
  features: string[];
  limits: { admins?: number; messagesPerMonth?: number };
  active: boolean;
  highlight: boolean;
  sort: number;
}

export interface Subscription {
  status: 'none' | 'trialing' | 'active' | 'past_due' | 'cancelled' | 'expired';
  planId?: string;
  planName?: string;
  interval?: Interval;
  startAt?: string;
  currentPeriodStart?: string;
  renewsAt?: string;
  cancelAtPeriodEnd?: boolean;
  price?: number;
  currency?: string;
  daysRemaining?: number | null;
  gateway?: string;
}

export interface Usage {
  key: string;
  label: string;
  used: number;
  limit: number | null | undefined;
}

export interface CurrentSubscription {
  subscription: Subscription;
  plan: Plan | null;
  usage: Usage[];
  gateways: { id: string; label: string; currencies: string[]; mode: string }[];
  paymentsEnabled: boolean;
}

export interface HistoryEntry {
  id: string;
  action: string;
  planName: string;
  interval?: Interval;
  amount?: number;
  currency?: string;
  periodStart?: string;
  periodEnd?: string;
  by?: string;
  createdAt: string;
}

export interface Invoice {
  id: string;
  number: string;
  description: string;
  amount: number;
  currency: string;
  status: string;
  periodStart: string;
  periodEnd: string;
  createdAt: string;
}

export interface CheckoutResponse {
  transactionId: string;
  gateway: string;
  orderId: string;
  kind: 'razorpay_js' | 'redirect' | 'form_post';
  params: Record<string, unknown>;
}

@Injectable({ providedIn: 'root' })
export class SubscriptionApi {
  private readonly api = inject(ApiService);

  plans(all = false) {
    return this.api.get<{ items: Plan[] }>('/subscriptions/plans', all ? { all: true } : undefined).then((r) => r.items);
  }
  createPlan(plan: Plan) {
    return this.api.post<Plan>('/subscriptions/plans', plan);
  }
  updatePlan(id: string, plan: Partial<Plan>) {
    return this.api.patch<Plan>(`/subscriptions/plans/${id}`, plan);
  }
  deletePlan(id: string) {
    return this.api.delete(`/subscriptions/plans/${id}`);
  }
  current() {
    return this.api.get<CurrentSubscription>('/subscriptions/current');
  }
  history() {
    return this.api.get<{ history: HistoryEntry[]; payments: Transaction[]; invoices: Invoice[] }>('/subscriptions/history');
  }
  checkout(planId: string, interval: Interval, gateway: string) {
    return this.api.post<CheckoutResponse>('/subscriptions/checkout', { planId, interval, gateway });
  }
  cancel(cancel: boolean) {
    return this.api.post<CurrentSubscription>('/subscriptions/cancel', { cancel });
  }
  invoice(id: string) {
    return this.api.download(`/subscriptions/invoices/${id}`);
  }
}

export const INTERVALS: { id: Interval; label: string; per: string }[] = [
  { id: 'monthly', label: 'Monthly', per: '/month' },
  { id: 'half_yearly', label: 'Half-yearly', per: '/6 months' },
  { id: 'annual', label: 'Annual', per: '/year' },
];
