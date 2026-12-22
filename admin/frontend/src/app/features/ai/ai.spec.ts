import { Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { AuthService } from '../../core/auth/auth.service';
import { AiService } from './ai.service';
import { ModelConfigTab } from './model-config';
import { TestModelsTab } from './test-models';
import { AiConfig, FEATURE_ORDER, PROVIDER_ORDER } from './ai.models';

function config(over: Partial<AiConfig['providers']['openai']> = {}): AiConfig {
  const providers = Object.fromEntries(
    PROVIDER_ORDER.map((p) => [p, { enabled: false, configured: false, keyHint: '', textModel: `${p}-text`, imageModel: '', options: { vertexProject: '', vertexLocation: '', baseUrl: '', siteUrl: '', appName: '' } }]),
  ) as AiConfig['providers'];
  providers.openai = { ...providers.openai, enabled: true, configured: true, keyHint: '••••1234', imageModel: 'gpt-image-1', ...over };
  const catalog = Object.fromEntries(
    PROVIDER_ORDER.map((p) => [p, { label: p.toUpperCase(), capabilities: p === 'openai' ? ['text', 'image'] : ['text'], defaultTextModel: '', defaultImageModel: '', keyHelp: 'help', docs: 'https://example.com' }]),
  ) as AiConfig['catalog'];
  return {
    providers, catalog,
    features: Object.fromEntries(FEATURE_ORDER.map((f) => [f, { provider: '', model: '', temperature: null }])) as AiConfig['features'],
    featureCatalog: Object.fromEntries(FEATURE_ORDER.map((f) => [f, { label: f, capability: f.endsWith('image') ? 'image' : 'text' }])) as AiConfig['featureCatalog'],
    pricing: {}, safety: { maxTokens: 2000, redactPii: true, logPrompts: false, dataSharingAcknowledged: false },
    budget: { monthlyLimit: 0, currency: 'USD', thresholds: [50, 80, 100], hardStop: false },
  };
}

async function render<T>(cmp: Type<T>, perms: string[], ai: Partial<AiService>) {
  await TestBed.configureTestingModule({
    imports: [cmp],
    providers: [
      provideRouter([]),
      provideNoopAnimations(),
      { provide: AiService, useValue: ai },
      { provide: AuthService, useValue: { can: (p: string) => perms.includes(p) } },
    ],
  }).compileComponents();
  const fixture = TestBed.createComponent(cmp);
  await fixture.whenStable();
  fixture.detectChanges();
  await fixture.whenStable();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

describe('AI model config', () => {
  it('shows masked key hints, never key values, and flags unpriced models', async () => {
    const { el } = await render(ModelConfigTab, ['ai.view', 'ai.manage_settings'], { config: vi.fn().mockResolvedValue(config()) });
    expect(el.textContent).toContain('Saved: ••••1234');
    expect(el.textContent).toContain('No price for openai:openai-text');
    expect(el.querySelectorAll('article.provider').length).toBe(6);
  });

  it('is read-only without manage permission', async () => {
    const { el } = await render(ModelConfigTab, ['ai.view'], { config: vi.fn().mockResolvedValue(config()) });
    expect(el.textContent).toContain('You can view this configuration');
    expect([...el.querySelectorAll('button')].some((b) => b.textContent?.includes('Save configuration'))).toBe(false);
  });
});

describe('AI test models', () => {
  it('runs a prompt against the enabled provider and shows metrics', async () => {
    const test = vi.fn().mockResolvedValue({ kind: 'text', text: 'ready', inputTokens: 10, outputTokens: 2, latencyMs: 321, estimatedCost: 0, priced: false, provider: 'openai', model: 'openai-text' });
    const { fixture, el } = await render(TestModelsTab, ['ai.view', 'ai.create'], { config: vi.fn().mockResolvedValue(config()), test });
    el.querySelector<HTMLFormElement>('form')!.dispatchEvent(new Event('submit'));
    await fixture.whenStable();
    fixture.detectChanges();
    expect(test).toHaveBeenCalledWith(expect.objectContaining({ provider: 'openai', model: 'openai-text', kind: 'text' }));
    expect(el.textContent).toContain('ready');
    expect(el.textContent).toContain('321 ms');
    expect(el.textContent).toContain('unpriced');
  });

  it('explains when no provider is enabled', async () => {
    const { el } = await render(TestModelsTab, ['ai.create'], { config: vi.fn().mockResolvedValue(config({ enabled: false })) });
    expect(el.textContent).toContain('No provider is enabled');
  });
});
