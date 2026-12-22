import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DecimalPipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint, MatPrefix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatIcon } from '@angular/material/icon';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { StateView } from '../../shared/components/state';
import { AiService } from './ai.service';
import { BudgetStatus } from './ai.models';

const PRESET_THRESHOLDS = [50, 80, 100];

@Component({
  selector: 'adm-ai-budget',
  imports: [FormsModule, DecimalPipe, MatButton, MatFormField, MatLabel, MatHint, MatPrefix, MatInput, MatSlideToggle, MatCheckbox, MatIcon, StateView],
  template: `
    @if (error()) {
      <adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" />
    } @else if (!status()) {
      <adm-state kind="loading" />
    } @else {
      @let s = status()!;
      <section class="panel progress" aria-labelledby="mtd-title">
        <div class="panel__head">
          <h3 id="mtd-title">Spend this month ({{ s.monthToDate.month }})</h3>
          @if (s.blocked) { <span class="err"><mat-icon inline>block</mat-icon> AI calls are paused (hard stop)</span> }
        </div>
        <p><strong>{{ '$' + (s.monthToDate.cost | number: '1.2-2') }}</strong>
          @if (s.monthlyLimit) { of {{ '$' + (s.monthlyLimit | number: '1.2-2') }} · {{ s.percentUsed }}% } @else { · no budget set }
          · {{ s.monthToDate.calls | number }} calls</p>
        @if (s.monthlyLimit) {
          <div class="bar" [class.is-warn]="(s.percentUsed ?? 0) >= 80" [class.is-over]="(s.percentUsed ?? 0) >= 100" role="progressbar"
            aria-label="Budget used" [attr.aria-valuenow]="s.percentUsed" aria-valuemin="0" aria-valuemax="100">
            <span [style.width.%]="min(s.percentUsed ?? 0, 100)"></span>
            @for (t of s.thresholds; track t) { @if (t < 100) { <i [style.left.%]="t"></i> } }
          </div>
        }
        <p class="meta">Estimates use the prices in Model Config. Calls to models without a price count as $0.</p>
      </section>

      <form class="block" (submit)="$event.preventDefault(); save()">
        <h2 class="adm-section-title">Budget alert</h2>
        <div class="adm-form-grid">
          <mat-form-field>
            <mat-label>Monthly budget (USD)</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input matInput type="number" min="0" step="1" name="limit" [(ngModel)]="limit" [disabled]="!canManage()" />
            <mat-hint>0 turns alerts off.</mat-hint>
          </mat-form-field>
        </div>
        <fieldset class="thresholds" [disabled]="!canManage()">
          <legend>Notify admins with AI access when spend reaches</legend>
          @for (t of presets; track t) {
            <mat-checkbox [checked]="thresholds().includes(t)" (change)="toggle(t, $event.checked)" [disabled]="!canManage()">{{ t }}%</mat-checkbox>
          }
          <mat-form-field class="custom">
            <mat-label>Custom %</mat-label>
            <input matInput type="number" min="1" max="200" name="custom" [(ngModel)]="custom" [disabled]="!canManage()" />
          </mat-form-field>
          <button mat-button type="button" (click)="addCustom()" [disabled]="!canManage() || !custom">Add</button>
          @for (t of extraThresholds(); track t) {
            <mat-checkbox [checked]="true" (change)="toggle(t, $event.checked)" [disabled]="!canManage()">{{ t }}%</mat-checkbox>
          }
        </fieldset>
        <mat-slide-toggle name="hardStop" [(ngModel)]="hardStop" [disabled]="!canManage()">
          Hard stop: block AI calls once the budget is reached
        </mat-slide-toggle>
        <p class="meta">Each alert is sent once per month. Notifications go to everyone with AI Model view access.</p>
        @if (canManage()) {
          <div class="adm-actions">
            <button mat-flat-button type="submit" [disabled]="saving()">Save budget</button>
          </div>
        }
      </form>
    }
  `,
  styleUrl: './ai.scss',
  styles: `
    .thresholds { display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: center; border: 0; padding: 0; margin: 0; legend { font-weight: 600; margin-bottom: 6px; } }
    .custom { width: 120px; }
  `,
})
export class BudgetTab {
  private readonly ai = inject(AiService);
  private readonly notify = inject(NotifyService);
  private readonly auth = inject(AuthService);
  protected readonly canManage = computed(() => this.auth.can('ai.manage_settings'));
  protected readonly presets = PRESET_THRESHOLDS;
  protected readonly status = signal<BudgetStatus | null>(null);
  protected readonly error = signal('');
  protected readonly saving = signal(false);
  protected readonly thresholds = signal<number[]>([]);
  protected readonly extraThresholds = computed(() => this.thresholds().filter((t) => !PRESET_THRESHOLDS.includes(t)));
  protected limit = 0;
  protected hardStop = false;
  protected custom: number | null = null;
  protected readonly min = Math.min;

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.error.set('');
    try {
      const s = await this.ai.budget();
      this.status.set(s);
      this.limit = s.monthlyLimit;
      this.hardStop = s.hardStop;
      this.thresholds.set([...s.thresholds]);
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : 'Could not load the budget.');
    }
  }

  protected toggle(t: number, on: boolean): void {
    this.thresholds.update((list) => (on ? [...new Set([...list, t])] : list.filter((x) => x !== t)).sort((a, b) => a - b));
  }

  protected addCustom(): void {
    const t = Math.round(Number(this.custom));
    if (t >= 1 && t <= 200) this.toggle(t, true);
    this.custom = null;
  }

  async save(): Promise<void> {
    if (this.limit < 0) return;
    this.saving.set(true);
    try {
      this.status.set(await this.ai.saveBudget({ monthlyLimit: Number(this.limit) || 0, thresholds: this.thresholds(), hardStop: this.hardStop }));
      this.notify.success('Budget saved.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.saving.set(false);
    }
  }
}
