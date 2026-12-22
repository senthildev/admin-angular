import { Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ChannelConfigForm } from './channel-config';
import { Composer } from './composer';
import { ChannelsService } from './channels.service';
import { ChannelConfig } from './channels.models';

const SMS: ChannelConfig = {
  channel: 'sms', provider: 'twilio', enabled: true, configured: true,
  fields: { accountSid: 'AC' + 'a'.repeat(32), fromNumber: '+15005550006' }, secrets: { authToken: '••••3456' },
  costPerMessage: 0.5, ratePerSecond: 5, callbackUrl: 'https://example.test/admin/api/v1/webhooks/channels/twilio',
};
const PROVIDERS = {
  msg91: { fields: ['senderId', 'defaultTemplateId', 'dltEntityId'], secrets: ['authKey'], required: ['senderId', 'defaultTemplateId'], requiredSecrets: ['authKey'] },
  twilio: { fields: ['accountSid', 'fromNumber', 'messagingServiceSid'], secrets: ['authToken'], required: ['accountSid'], requiredSecrets: ['authToken'] },
};

function fakeService() {
  return {
    save: vi.fn(async (_c: string, body: { secrets: Record<string, string> }) => ({ ...SMS, secrets: body.secrets['authToken'] ? { authToken: '••••9999' } : SMS.secrets })),
    test: vi.fn(async () => ({ ok: true, detail: 'Twilio account Acme is reachable' })),
    templates: vi.fn(async () => ({ items: [], pagination: { page: 1, page_size: 100, total_items: 0, total_pages: 0 } })),
    estimate: vi.fn(async () => ({ audienceSize: 3, estimatedCost: 1, sample: null, channels: [{ channel: 'sms', recipients: 2, excluded: { inactive: 1, noAddress: 0, optedOut: 0 }, estimatedCost: 1, configured: true, enabled: true }] })),
    recipients: vi.fn(async () => ({ items: [] })),
    preview: vi.fn(async () => ({})),
    testSend: vi.fn(async () => ({ results: [] })),
    createCampaign: vi.fn(async () => ({ id: 'c1' })),
  };
}

async function setup<T>(cmp: Type<T>, svc: ReturnType<typeof fakeService>) {
  await TestBed.configureTestingModule({
    imports: [cmp],
    providers: [provideRouter([]), provideNoopAnimations(), { provide: ChannelsService, useValue: svc }],
  }).compileComponents();
  return TestBed.createComponent(cmp);
}

describe('Channel config form', () => {
  it('shows only the masked secret hint and sends no secret unless replaced', async () => {
    const svc = fakeService();
    const f = await setup(ChannelConfigForm, svc);
    f.componentRef.setInput('config', SMS);
    f.componentRef.setInput('providers', PROVIDERS);
    f.componentRef.setInput('canEdit', true);
    await f.whenStable();
    const el: HTMLElement = f.nativeElement;
    expect(el.textContent).toContain('••••3456');
    expect(el.querySelector('input[type="password"]')).toBeNull();
    expect(el.textContent).toContain('webhooks/channels/twilio');
    el.querySelector<HTMLFormElement>('form')!.dispatchEvent(new Event('submit'));
    await f.whenStable();
    expect(svc.save).toHaveBeenCalledWith('sms', expect.objectContaining({ provider: 'twilio', secrets: {} }));
  });

  it('replacing a secret reveals a write-only password field', async () => {
    const svc = fakeService();
    const f = await setup(ChannelConfigForm, svc);
    f.componentRef.setInput('config', SMS);
    f.componentRef.setInput('providers', PROVIDERS);
    f.componentRef.setInput('canEdit', true);
    await f.whenStable();
    const el: HTMLElement = f.nativeElement;
    [...el.querySelectorAll('button')].find((b) => b.textContent?.includes('Replace'))!.click();
    await f.whenStable();
    const input = el.querySelector<HTMLInputElement>('input[type="password"]')!;
    input.value = 'new-token-9999';
    input.dispatchEvent(new Event('input'));
    el.querySelector<HTMLFormElement>('form')!.dispatchEvent(new Event('submit'));
    await f.whenStable();
    expect(svc.save).toHaveBeenCalledWith('sms', expect.objectContaining({ secrets: { authToken: 'new-token-9999' } }));
  });

  it('hides editing actions without manage permission', async () => {
    const f = await setup(ChannelConfigForm, fakeService());
    f.componentRef.setInput('config', SMS);
    f.componentRef.setInput('providers', PROVIDERS);
    f.componentRef.setInput('canEdit', false);
    await f.whenStable();
    expect([...(f.nativeElement as HTMLElement).querySelectorAll('button')].some((b) => b.textContent?.includes('Save'))).toBe(false);
  });
});

describe('Composer', () => {
  it('disables unconfigured channels and estimates recipients for the chosen audience', async () => {
    const svc = fakeService();
    const f = await setup(Composer, svc);
    f.componentRef.setInput('configs', [SMS, { ...SMS, channel: 'email', provider: '', configured: false, enabled: false, secrets: {} }]);
    await f.whenStable();
    const el: HTMLElement = f.nativeElement;
    const boxes = el.querySelectorAll<HTMLInputElement>('.channel input[type="checkbox"]');
    expect(boxes[0]!.disabled).toBe(true); // email not configured
    boxes[1]!.click(); // sms
    await new Promise((r) => setTimeout(r, 400));
    await f.whenStable();
    expect(svc.estimate).toHaveBeenCalledWith(['sms'], { mode: 'all' });
    expect(el.querySelector('.total__n')?.textContent?.trim()).toBe('2');
    expect(el.textContent).toContain('1 inactive');
  });
});
