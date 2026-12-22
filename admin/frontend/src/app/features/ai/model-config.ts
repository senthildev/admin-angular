import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint, MatPrefix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect } from '@angular/material/select';
import { MatOption } from '@angular/material/core';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MatAutocomplete, MatAutocompleteTrigger } from '@angular/material/autocomplete';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { StateView } from '../../shared/components/state';
import { StatusChip } from '../../shared/components/status-chip';
import { AiService } from './ai.service';
import { AiConfig, FEATURE_ORDER, FeatureId, PROVIDER_ORDER, Price, ProviderId } from './ai.models';

interface PriceRow extends Price {
  key: string;
}

@Component({
  selector: 'adm-ai-model-config',
  imports: [
    FormsModule, MatButton, MatIconButton, MatFormField, MatLabel, MatHint, MatPrefix, MatInput, MatSelect, MatOption,
    MatSlideToggle, MatCheckbox, MatIcon, MatTooltip, MatAutocomplete, MatAutocompleteTrigger, MatProgressSpinner, StateView, StatusChip,
  ],
  templateUrl: './model-config.html',
  styleUrl: './ai.scss',
})
export class ModelConfigTab {
  private readonly ai = inject(AiService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly auth = inject(AuthService);

  protected readonly canManage = computed(() => this.auth.can('ai.manage_settings'));
  protected readonly providerIds = PROVIDER_ORDER;
  protected readonly featureIds = FEATURE_ORDER;
  protected readonly cfg = signal<AiConfig | null>(null);
  protected readonly error = signal('');
  protected readonly saving = signal(false);
  protected readonly keys = signal<Partial<Record<ProviderId, string>>>({});
  protected readonly keyBusy = signal<ProviderId | null>(null);
  protected readonly modelLists = signal<Partial<Record<ProviderId, string[]>>>({});
  protected readonly loadingModels = signal<ProviderId | null>(null);
  protected readonly prices = signal<PriceRow[]>([]);
  protected readonly dirty = signal(false);

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.error.set('');
    try {
      const cfg = await this.ai.config();
      this.cfg.set(cfg);
      this.prices.set(Object.entries(cfg.pricing).map(([key, p]) => ({ key, ...p })).sort((a, b) => a.key.localeCompare(b.key)));
      this.dirty.set(false);
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : 'Could not load the AI configuration.');
    }
  }

  protected touch(): void {
    this.dirty.set(true);
  }

  protected providersFor(feature: FeatureId): ProviderId[] {
    const cfg = this.cfg()!;
    const cap = cfg.featureCatalog[feature].capability;
    return PROVIDER_ORDER.filter((p) => cfg.catalog[p].capabilities.includes(cap));
  }

  protected status(p: ProviderId): string {
    const c = this.cfg()!.providers[p];
    return c.enabled && c.configured ? 'ready' : c.configured ? 'configured' : 'unconfigured';
  }

  protected setKeyDraft(p: ProviderId, value: string): void {
    this.keys.update((k) => ({ ...k, [p]: value }));
  }

  async saveKey(p: ProviderId): Promise<void> {
    const key = (this.keys()[p] ?? '').trim();
    if (key.length < 8) {
      this.notify.info('That key looks too short.');
      return;
    }
    this.keyBusy.set(p);
    try {
      const out = await this.ai.setKey(p, key);
      this.cfg.update((c) => (c ? { ...c, providers: { ...c.providers, [p]: { ...c.providers[p], keyHint: out.keyHint, configured: true } } } : c));
      this.keys.update((k) => ({ ...k, [p]: '' }));
      this.notify.success(`${this.cfg()!.catalog[p].label} key saved.`);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.keyBusy.set(null);
    }
  }

  async removeKey(p: ProviderId): Promise<void> {
    const label = this.cfg()!.catalog[p].label;
    const ok = await this.confirm.ask({ title: `Remove the ${label} key?`, message: 'Features routed to this provider stop working until a new key is added.', confirmLabel: 'Remove key', danger: true });
    if (!ok.confirmed) return;
    this.keyBusy.set(p);
    try {
      const out = await this.ai.clearKey(p);
      this.cfg.update((c) => (c ? { ...c, providers: { ...c.providers, [p]: { ...c.providers[p], ...out } } } : c));
      this.notify.success('Key removed.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.keyBusy.set(null);
    }
  }

  async loadModels(p: ProviderId): Promise<void> {
    this.loadingModels.set(p);
    try {
      const { models } = await this.ai.models(p);
      this.modelLists.update((m) => ({ ...m, [p]: models }));
      this.notify.info(models.length ? `${models.length} models available.` : 'This provider does not list models; type the model ID.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.loadingModels.set(null);
    }
  }

  protected filtered(p: ProviderId, text: string): string[] {
    const q = (text || '').toLowerCase();
    return (this.modelLists()[p] ?? []).filter((m) => m.toLowerCase().includes(q)).slice(0, 50);
  }

  protected addPrice(): void {
    this.prices.update((rows) => [...rows, { key: '', inputPer1M: 0, outputPer1M: 0, perImage: 0 }]);
    this.touch();
  }

  protected removePrice(i: number): void {
    this.prices.update((rows) => rows.filter((_, j) => j !== i));
    this.touch();
  }

  /** Model IDs in use that have no price yet (cost shows as unpriced for them). */
  protected readonly unpriced = computed(() => {
    const cfg = this.cfg();
    if (!cfg) return [];
    const priced = new Set(this.prices().map((r) => r.key));
    const used = new Set<string>();
    for (const p of PROVIDER_ORDER) {
      const c = cfg.providers[p];
      if (!c.enabled) continue;
      if (c.textModel) used.add(`${p}:${c.textModel}`);
      if (c.imageModel) used.add(`${p}:${c.imageModel}`);
    }
    for (const f of FEATURE_ORDER) {
      const r = cfg.features[f];
      if (r.provider && r.model) used.add(`${r.provider}:${r.model}`);
    }
    return [...used].filter((k) => !priced.has(k));
  });

  protected addPriceFor(key: string): void {
    this.prices.update((rows) => [...rows, { key, inputPer1M: 0, outputPer1M: 0, perImage: 0 }]);
    this.touch();
  }

  async save(): Promise<void> {
    const cfg = this.cfg();
    if (!cfg) return;
    const bad = this.prices().find((r) => !/^(gemini|openai|anthropic|xai|nvidia|openrouter):.+$/.test(r.key));
    if (bad) {
      this.notify.info('Price rows need a key like "openai:gpt-5".');
      return;
    }
    this.saving.set(true);
    try {
      const pricing: Record<string, Price> = {};
      for (const r of this.prices()) pricing[r.key] = { inputPer1M: +r.inputPer1M || 0, outputPer1M: +r.outputPer1M || 0, perImage: +r.perImage || 0 };
      const providers = Object.fromEntries(
        PROVIDER_ORDER.map((p) => [p, { enabled: cfg.providers[p].enabled, textModel: cfg.providers[p].textModel.trim(), imageModel: cfg.providers[p].imageModel.trim(), options: cfg.providers[p].options }]),
      );
      const features = Object.fromEntries(
        FEATURE_ORDER.map((f) => {
          const r = cfg.features[f];
          const t = r.temperature === null || (r.temperature as unknown) === '' ? null : Number(r.temperature);
          return [f, { provider: r.provider, model: r.model.trim(), temperature: t }];
        }),
      );
      const out = await this.ai.saveConfig({ providers, features, pricing, safety: { ...cfg.safety, maxTokens: Number(cfg.safety.maxTokens) } });
      this.cfg.set(out);
      this.dirty.set(false);
      this.notify.success('AI configuration saved.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.saving.set(false);
    }
  }
}
