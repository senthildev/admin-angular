import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { PageResult } from '../../core/models/api.models';

export type GatewayId = 'razorpay' | 'paytm' | 'phonepe' | 'stripe';
export type TxStatus = 'created' | 'pending' | 'captured' | 'failed' | 'refunded' | 'partially_refunded';

export interface GatewaySettings {
  gateway: GatewayId;
  label: string;
  enabled: boolean;
  mode: 'test' | 'live';
  public: Record<string, string>;
  secrets: Record<string, { set: boolean; hint: string }>;
  fields: { public: Record<string, string>; secrets: Record<string, string> };
  supportedCurrencies: string[];
  currencies: string[];
  defaultCurrency: string;
  status: 'unconfigured' | 'incomplete' | 'configured' | 'enabled';
  testable: boolean;
  lastTest: { ok: boolean; supported: boolean; message: string; at: string } | null;
  webhookUrl: string;
}

export interface TxUser {
  uid: string;
  name: string;
  email: string;
}

export interface Transaction {
  id: string;
  orderId: string;
  providerPaymentId: string;
  user: TxUser;
  gateway: GatewayId;
  mode: string;
  amount: number;
  currency: string;
  method: string;
  status: TxStatus;
  refundStatus: string;
  refundedAmount: number;
  capturedAmount: number;
  purpose: 'subscription' | 'order';
  description: string;
  createdAt: string;
  flags: string[];
}

export interface TimelineEntry {
  at: string;
  kind: string;
  message: string;
  [key: string]: unknown;
}

export interface Refund {
  id: string;
  amount: number;
  status: 'pending' | 'processed' | 'failed';
  providerRefundId: string;
  reason: string;
  requestedAt: string;
  requestedBy?: string;
  processedAt?: string;
}

export interface TransactionDetail extends Transaction {
  timeline: TimelineEntry[];
  refunds: Refund[];
  metadata: Record<string, unknown>;
  capturedAt?: string;
  webhookEvents: { id: string; type: string; outcome: string; eventId: string; createdAt: string; amount: number | null }[];
  audit: { action: string; summary: string; actorEmail: string; createdAt: string }[];
}

export interface PaymentSummary {
  days: number;
  currency: string;
  transactions: number;
  byStatus: Partial<Record<TxStatus, number>>;
  revenue: Record<string, number>;
  refunded: Record<string, number>;
  byGateway: Record<string, number>;
  successRate: number | null;
  series: { labels: string[]; values: number[] };
  recent: Transaction[];
  gatewaysEnabled: GatewayId[];
}

export interface TxFilters {
  q?: string;
  gateway?: string;
  status?: string;
  currency?: string;
  purpose?: string;
  from?: string;
  to?: string;
  min_amount?: number | null;
  max_amount?: number | null;
}

@Injectable({ providedIn: 'root' })
export class PaymentsApi {
  private readonly api = inject(ApiService);

  summary(days = 30) {
    return this.api.get<PaymentSummary>('/payments/summary', { days });
  }
  gateways() {
    return this.api.get<{ items: GatewaySettings[] }>('/payments/settings').then((r) => r.items);
  }
  saveGateway(id: GatewayId, body: Partial<{ enabled: boolean; mode: string; public: Record<string, string>; secrets: Record<string, string>; currencies: string[]; defaultCurrency: string }>) {
    return this.api.put<GatewaySettings>(`/payments/settings/${id}`, body);
  }
  testGateway(id: GatewayId) {
    return this.api.post<{ ok: boolean; supported: boolean; message: string }>(`/payments/settings/${id}/test`);
  }
  transactions(filters: TxFilters, page: number, pageSize: number, sort = 'createdAt', dir: 'asc' | 'desc' = 'desc') {
    return this.api.get<PageResult<Transaction>>('/payments/transactions', { ...filters, page, page_size: pageSize, sort, dir });
  }
  exportCsv(filters: TxFilters) {
    return this.api.download('/payments/transactions/export', { ...filters });
  }
  transaction(id: string) {
    return this.api.get<TransactionDetail>(`/payments/transactions/${id}`);
  }
  refund(id: string, body: { amount?: number; reason: string; password: string }) {
    return this.api.post<{ refundId: string; status: string; amount: number }>(`/payments/transactions/${id}/refund`, body);
  }
}

/** Formats minor units (paise/cents) with the currency symbol. */
export function money(minor: number | null | undefined, currency = 'INR'): string {
  if (minor === null || minor === undefined) return '—';
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency, maximumFractionDigits: 2 }).format(minor / 100);
  } catch {
    return `${currency} ${(minor / 100).toFixed(2)}`;
  }
}

export const STATUS_LABELS: Record<string, string> = {
  created: 'Created', pending: 'Pending', captured: 'Captured', failed: 'Failed', refunded: 'Refunded',
  partially_refunded: 'Partly refunded',
};

export const GATEWAY_LABELS: Record<GatewayId, string> = { razorpay: 'Razorpay', paytm: 'Paytm', phonepe: 'PhonePe', stripe: 'Stripe' };

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
