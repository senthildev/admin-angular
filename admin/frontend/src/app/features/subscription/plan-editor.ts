import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatError, MatFormField, MatHint, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { ApiError } from '../../core/models/api.models';
import { Plan, SubscriptionApi } from './subscription.api';

/** Create or edit a subscription plan (prices are major units, e.g. rupees). */
@Component({
  selector: 'adm-plan-editor',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatButton, MatCheckbox, MatError, MatFormField, MatHint, MatLabel, MatInput, MatSlideToggle],
  template: `
    <h2 mat-dialog-title>{{ data ? 'Edit ' + data.name : 'New plan' }}</h2>
    <form [formGroup]="form" (ngSubmit)="save()">
      <mat-dialog-content>
        <div class="adm-form-grid">
          <mat-form-field>
            <mat-label>Plan ID</mat-label>
            <input matInput formControlName="id" [readonly]="!!data" class="adm-mono" />
            <mat-hint>Lowercase letters, digits, underscores. Can't change later.</mat-hint>
            <mat-error>Use lowercase letters, digits and underscores (2–40).</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Name</mat-label>
            <input matInput formControlName="name" maxlength="60" />
            <mat-error>Enter a name.</mat-error>
          </mat-form-field>
          <mat-form-field class="span-2">
            <mat-label>Description</mat-label>
            <input matInput formControlName="description" maxlength="300" />
          </mat-form-field>
          <mat-form-field>
            <mat-label>Currency</mat-label>
            <input matInput formControlName="currency" maxlength="3" class="adm-mono" />
          </mat-form-field>
          <mat-form-field>
            <mat-label>Sort order</mat-label>
            <input matInput type="number" formControlName="sort" min="0" max="999" />
          </mat-form-field>
          <mat-form-field>
            <mat-label>Monthly price</mat-label>
            <input matInput type="number" formControlName="monthly" min="0" />
            <mat-hint>Leave empty if not offered.</mat-hint>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Half-yearly price</mat-label>
            <input matInput type="number" formControlName="half_yearly" min="0" />
          </mat-form-field>
          <mat-form-field>
            <mat-label>Annual price</mat-label>
            <input matInput type="number" formControlName="annual" min="0" />
          </mat-form-field>
          <span></span>
          <mat-form-field>
            <mat-label>Console users limit</mat-label>
            <input matInput type="number" formControlName="admins" min="0" />
            <mat-hint>0 = unlimited</mat-hint>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Messages per month</mat-label>
            <input matInput type="number" formControlName="messagesPerMonth" min="0" />
            <mat-hint>0 = unlimited</mat-hint>
          </mat-form-field>
          <mat-form-field class="span-2">
            <mat-label>Features (one per line)</mat-label>
            <textarea matInput formControlName="features" rows="5"></textarea>
          </mat-form-field>
        </div>
        <div class="toggles">
          <mat-slide-toggle formControlName="active">Available for purchase</mat-slide-toggle>
          <mat-checkbox formControlName="highlight">Highlight as most popular</mat-checkbox>
        </div>
        @if (error()) { <p class="err" role="alert">{{ error() }}</p> }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" (click)="ref.close()">Cancel</button>
        <button mat-flat-button type="submit" [disabled]="busy()">Save plan</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    .toggles { display: flex; gap: 24px; flex-wrap: wrap; margin: 8px 0; }
    .err { margin: 8px 0 0; padding: 8px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
  `,
})
export class PlanEditor {
  protected readonly data = inject<Plan | null>(MAT_DIALOG_DATA);
  protected readonly ref = inject(MatDialogRef<PlanEditor, boolean>);
  private readonly api = inject(SubscriptionApi);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly form = new FormGroup({
    id: new FormControl(this.data?.id ?? '', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[a-z][a-z0-9_]{1,39}$/)] }),
    name: new FormControl(this.data?.name ?? '', { nonNullable: true, validators: [Validators.required, Validators.maxLength(60)] }),
    description: new FormControl(this.data?.description ?? '', { nonNullable: true }),
    currency: new FormControl(this.data?.currency ?? 'INR', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[A-Za-z]{3}$/)] }),
    sort: new FormControl(this.data?.sort ?? 10, { nonNullable: true }),
    monthly: new FormControl<number | null>(this.data?.prices.monthly ?? null, Validators.min(0)),
    half_yearly: new FormControl<number | null>(this.data?.prices.half_yearly ?? null, Validators.min(0)),
    annual: new FormControl<number | null>(this.data?.prices.annual ?? null, Validators.min(0)),
    admins: new FormControl(this.data?.limits.admins ?? 0, { nonNullable: true, validators: Validators.min(0) }),
    messagesPerMonth: new FormControl(this.data?.limits.messagesPerMonth ?? 0, { nonNullable: true, validators: Validators.min(0) }),
    features: new FormControl((this.data?.features ?? []).join('\n'), { nonNullable: true }),
    active: new FormControl(this.data?.active ?? true, { nonNullable: true }),
    highlight: new FormControl(this.data?.highlight ?? false, { nonNullable: true }),
  });

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const num = (x: number | null) => (x === null || (x as unknown) === '' ? null : Number(x));
    const plan = {
      id: v.id, name: v.name.trim(), description: v.description.trim(), currency: v.currency.toUpperCase(), sort: Number(v.sort),
      prices: { monthly: num(v.monthly), half_yearly: num(v.half_yearly), annual: num(v.annual) },
      limits: { admins: Number(v.admins), messagesPerMonth: Number(v.messagesPerMonth) },
      features: v.features.split('\n').map((f) => f.trim()).filter(Boolean).slice(0, 20), active: v.active, highlight: v.highlight,
    } as unknown as Plan;
    this.busy.set(true);
    this.error.set('');
    try {
      if (this.data) {
        const { id: _id, ...patch } = plan;
        await this.api.updatePlan(this.data.id, patch);
      } else {
        await this.api.createPlan(plan);
      }
      this.ref.close(true);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'The plan could not be saved.');
    } finally {
      this.busy.set(false);
    }
  }
}
