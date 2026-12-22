import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DecimalPipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect } from '@angular/material/select';
import { MatOption } from '@angular/material/core';
import { MatIcon } from '@angular/material/icon';
import { MatAutocomplete, MatAutocompleteTrigger } from '@angular/material/autocomplete';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { StateView } from '../../shared/components/state';
import { AiService } from './ai.service';
import { AiConfig, PROVIDER_ORDER, ProviderId, TestResult } from './ai.models';

/** Playground: run a prompt against any enabled provider/model and see output, tokens, latency and cost. */
@Component({
  selector: 'adm-ai-test-models',
  imports: [FormsModule, DecimalPipe, MatButton, MatButtonToggle, MatButtonToggleGroup, MatFormField, MatLabel, MatHint, MatInput, MatSelect, MatOption, MatIcon, MatAutocomplete, MatAutocompleteTrigger, StateView],
  template: `
    @if (!cfg()) {
      <adm-state [kind]="loadError() ? 'error' : 'loading'" [message]="loadError()" />
    } @else if (!enabled().length) {
      <adm-state icon="neurology" title="No provider is enabled" message="Add a key and enable a provider in Model Config, then test it here." />
    } @else {
      <div class="split">
        <form class="block" (submit)="$event.preventDefault(); run()">
          <mat-button-toggle-group name="kind" [(ngModel)]="kind" (ngModelChange)="onProvider()" aria-label="Output type" hideSingleSelectionIndicator>
            <mat-button-toggle value="text">Text</mat-button-toggle>
            <mat-button-toggle value="image" [disabled]="!imageProviders().length">Image</mat-button-toggle>
          </mat-button-toggle-group>
          <div class="adm-form-grid">
            <mat-form-field>
              <mat-label>Provider</mat-label>
              <mat-select name="provider" [(ngModel)]="provider" (ngModelChange)="onProvider()">
                @for (p of kind === 'image' ? imageProviders() : enabled(); track p) { <mat-option [value]="p">{{ cfg()!.catalog[p].label }}</mat-option> }
              </mat-select>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Model</mat-label>
              <input matInput name="model" [(ngModel)]="model" [matAutocomplete]="auto" required />
              <mat-autocomplete #auto="matAutocomplete">
                @for (m of modelOptions(); track m) { <mat-option [value]="m">{{ m }}</mat-option> }
              </mat-autocomplete>
              <mat-hint><button type="button" class="link" (click)="loadModels()" [disabled]="loadingModels()">Load available models</button></mat-hint>
            </mat-form-field>
          </div>
          @if (kind === 'text') {
            <mat-form-field>
              <mat-label>System prompt (optional)</mat-label>
              <textarea matInput name="system" rows="2" [(ngModel)]="system" maxlength="4000"></textarea>
            </mat-form-field>
          }
          <mat-form-field>
            <mat-label>{{ kind === 'image' ? 'Image description' : 'Prompt' }}</mat-label>
            <textarea matInput name="prompt" rows="6" [(ngModel)]="prompt" maxlength="8000" required></textarea>
            <mat-hint>Emails and phone numbers are redacted before sending when redaction is on.</mat-hint>
          </mat-form-field>
          @if (kind === 'text') {
            <div class="adm-form-grid">
              <mat-form-field>
                <mat-label>Max output tokens</mat-label>
                <input matInput type="number" name="maxTokens" min="16" max="8000" [(ngModel)]="maxTokens" />
              </mat-form-field>
              <mat-form-field>
                <mat-label>Temperature (optional)</mat-label>
                <input matInput type="number" name="temperature" min="0" max="2" step="0.1" [(ngModel)]="temperature" />
              </mat-form-field>
            </div>
          }
          <div class="adm-actions">
            <button mat-flat-button type="submit" [disabled]="busy() || !canRun() || !prompt.trim() || !model.trim()">
              @if (busy()) { <span>Running…</span> } @else { <span>Run</span> }
            </button>
          </div>
          @if (!canRun()) { <p class="meta">Running tests needs the AI Model “Create” permission.</p> }
        </form>

        <section class="panel" aria-live="polite" aria-label="Result">
          <h3>Result</h3>
          @if (error()) {
            <p class="err" role="alert"><mat-icon inline>error</mat-icon> {{ error() }}</p>
          } @else if (result(); as r) {
            <div class="metrics">
              <span class="metric"><mat-icon inline>speed</mat-icon><strong>{{ r.latencyMs | number }} ms</strong></span>
              @if (r.kind === 'text') {
                <span class="metric">In <strong>{{ r.inputTokens | number }}</strong></span>
                <span class="metric">Out <strong>{{ r.outputTokens | number }}</strong></span>
              }
              <span class="metric">Cost <strong>{{ r.priced ? '$' + r.estimatedCost.toFixed(5) : 'unpriced' }}</strong></span>
              <span class="metric adm-mono">{{ r.model }}</span>
              @if (r.finishReason) { <span class="metric">{{ r.finishReason }}</span> }
            </div>
            @if (r.kind === 'image' && r.image) {
              <img class="output-img" [src]="r.image" alt="Generated image" />
            } @else {
              <pre class="output">{{ r.text }}</pre>
            }
          } @else {
            <p class="adm-muted">Run a prompt to see the output, tokens, latency and estimated cost. Test calls are logged under the “test” feature.</p>
          }
        </section>
      </div>
    }
  `,
  styleUrl: './ai.scss',
  styles: `.link { border: 0; background: none; padding: 0; color: var(--adm-primary-strong); cursor: pointer; font: inherit; text-decoration: underline; }`,
})
export class TestModelsTab {
  private readonly ai = inject(AiService);
  private readonly auth = inject(AuthService);
  protected readonly cfg = signal<AiConfig | null>(null);
  protected readonly loadError = signal('');
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly result = signal<TestResult | null>(null);
  protected readonly models = signal<string[]>([]);
  protected readonly loadingModels = signal(false);
  protected readonly canRun = computed(() => this.auth.can('ai.create'));
  protected readonly enabled = computed(() => {
    const c = this.cfg();
    return c ? PROVIDER_ORDER.filter((p) => c.providers[p].enabled && c.providers[p].configured) : [];
  });
  protected readonly imageProviders = computed(() => this.enabled().filter((p) => this.cfg()!.catalog[p].capabilities.includes('image')));

  protected kind: 'text' | 'image' = 'text';
  protected provider: ProviderId = 'gemini';
  protected model = '';
  protected system = '';
  protected prompt = 'Write a two-sentence welcome message for new users of our platform.';
  protected maxTokens = 512;
  protected temperature: number | null = null;

  constructor() {
    void this.init();
  }

  private async init(): Promise<void> {
    try {
      this.cfg.set(await this.ai.config());
      this.provider = this.enabled()[0] ?? 'gemini';
      this.onProvider();
    } catch (err) {
      this.loadError.set(err instanceof Error ? err.message : 'Could not load providers.');
    }
  }

  protected modelOptions(): string[] {
    const q = this.model.toLowerCase();
    return this.models().filter((m) => m.toLowerCase().includes(q)).slice(0, 50);
  }

  protected onProvider(): void {
    const c = this.cfg();
    if (!c) return;
    const list = this.kind === 'image' ? this.imageProviders() : this.enabled();
    if (!list.includes(this.provider) && list[0]) this.provider = list[0];
    const p = c.providers[this.provider];
    this.model = (this.kind === 'image' ? p?.imageModel : p?.textModel) ?? '';
    this.models.set([]);
  }

  async loadModels(): Promise<void> {
    this.loadingModels.set(true);
    try {
      this.models.set((await this.ai.models(this.provider)).models);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Could not list models.');
    } finally {
      this.loadingModels.set(false);
    }
  }

  async run(): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    this.result.set(null);
    try {
      this.result.set(
        await this.ai.test({
          provider: this.provider, model: this.model.trim(), prompt: this.prompt, system: this.system, kind: this.kind,
          maxTokens: Number(this.maxTokens) || 512,
          temperature: this.temperature === null || (this.temperature as unknown) === '' ? null : Number(this.temperature),
        }),
      );
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'The test failed.');
    } finally {
      this.busy.set(false);
    }
  }
}
