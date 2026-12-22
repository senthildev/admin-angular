import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { signal } from '@angular/core';
import { AuthService } from '../../core/auth/auth.service';
import { money } from '../payments/payments.api';
import { PaymentsApi } from '../payments/payments.api';
import { PaymentSettingsPage } from '../payments/payment-settings';
import { CurrentSubscription, Plan, SubscriptionApi } from './subscription.api';
import { SubscriptionPage } from './subscription-page';

const plan = (over: Partial<Plan>): Plan => ({
  id: 'starter_basic', name: 'Starter Basic', description: '', currency: 'INR', prices: { monthly: 999, annual: 9999 },
  features: ['Email channel'], limits: { admins: 3 }, active: true, highlight: false, sort: 1, ...over,
});
const PLANS = [plan({}), plan({ id: 'pro_pack', name: 'Pro Pack', prices: { monthly: 2999, annual: 29999 }, highlight: true, sort: 2, features: ['Email channel', 'AI'] })];

function current(over: Partial<CurrentSubscription> = {}): CurrentSubscription {
  return { subscription: { status: 'none' }, plan: null, usage: [{ key: 'admins', label: 'Console users', used: 1, limit: undefined }],
    gateways: [], paymentsEnabled: false, ...over };
}

async function render(cur: CurrentSubscription, perms: string[]) {
  const api = {
    current: vi.fn().mockResolvedValue(cur), plans: vi.fn().mockResolvedValue(PLANS),
    history: vi.fn().mockResolvedValue({ history: [], payments: [], invoices: [] }), checkout: vi.fn(), cancel: vi.fn(),
  };
  TestBed.configureTestingModule({
    imports: [SubscriptionPage],
    providers: [provideRouter([]), provideNoopAnimations(), { provide: SubscriptionApi, useValue: api },
      { provide: AuthService, useValue: { can: (p: string) => perms.includes(p), me: signal(null) } }],
  });
  const fixture = TestBed.createComponent(SubscriptionPage);
  await fixture.whenStable();
  fixture.detectChanges();
  await fixture.whenStable();
  return { fixture, el: fixture.nativeElement as HTMLElement, api };
}

describe('money', () => {
  it('formats minor units', () => {
    expect(money(299900, 'INR')).toContain('2,999');
    expect(money(null)).toBe('—');
  });
});

describe('SubscriptionPage', () => {
  it('shows plans from the API and explains when payments are not set up', async () => {
    const { el } = await render(current(), ['subscription.view', 'subscription.edit', 'payment.manage_settings']);
    expect(el.textContent).toContain('No active plan');
    expect(el.textContent).toContain("Online payments aren't set up yet");
    const names = [...el.querySelectorAll('.plan h3')].map((h) => h.textContent?.trim());
    expect(names).toEqual(['Starter Basic', 'Pro Pack']);
    const buttons = [...el.querySelectorAll<HTMLButtonElement>('.plan > button')];
    expect(buttons.every((b) => b.disabled)).toBe(true);
  });

  it('labels upgrade and downgrade against the current plan', async () => {
    const cur = current({
      subscription: { status: 'active', planId: 'starter_basic', planName: 'Starter Basic', interval: 'monthly', renewsAt: '2026-12-01T00:00:00Z', daysRemaining: 20 },
      plan: PLANS[0]!, paymentsEnabled: true, gateways: [{ id: 'razorpay', label: 'Razorpay', currencies: ['INR'], mode: 'test' }],
    });
    const { el } = await render(cur, ['subscription.view', 'subscription.edit']);
    const labels = [...el.querySelectorAll<HTMLButtonElement>('.plan > button')].map((b) => b.textContent?.trim());
    expect(labels).toEqual(['Renew', 'Upgrade']);
    expect(el.textContent).toContain('Cancel subscription');
  });

  it('hides buying and plan management without permission', async () => {
    const { el } = await render(current({ paymentsEnabled: true }), ['subscription.view']);
    expect(el.querySelectorAll('.plan > button').length).toBe(0);
    expect(el.textContent).not.toContain('Manage plans');
  });
});

describe('PaymentSettingsPage', () => {
  it('never shows stored secrets, only masked hints', async () => {
    const gw = {
      gateway: 'razorpay', label: 'Razorpay', enabled: true, mode: 'test', public: { keyId: 'rzp_test_1' },
      secrets: { keySecret: { set: true, hint: '••••cret' }, webhookSecret: { set: false, hint: '' } },
      fields: { public: { keyId: 'Key ID' }, secrets: { keySecret: 'Key secret', webhookSecret: 'Webhook secret' } },
      supportedCurrencies: ['INR'], currencies: ['INR'], defaultCurrency: 'INR', status: 'enabled', testable: true, lastTest: null,
      webhookUrl: 'https://example.test/admin/api/v1/webhooks/payments/razorpay',
    };
    TestBed.configureTestingModule({
      imports: [PaymentSettingsPage],
      providers: [provideNoopAnimations(), { provide: PaymentsApi, useValue: { gateways: vi.fn().mockResolvedValue([gw]) } }],
    });
    const fixture = TestBed.createComponent(PaymentSettingsPage);
    await fixture.whenStable();
    fixture.detectChanges();
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const secretInputs = [...el.querySelectorAll<HTMLInputElement>('input[type=password]')];
    expect(secretInputs.length).toBe(2);
    expect(secretInputs.every((i) => i.value === '')).toBe(true);
    expect(el.textContent).toContain('Saved (••••cret)');
    expect(el.textContent).toContain('/webhooks/payments/razorpay');
  });
});
