import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatError, MatFormField, MatHint, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatRadioButton, MatRadioGroup } from '@angular/material/radio';
import { ApiError } from '../../core/models/api.models';
import { PaymentsApi, TransactionDetail, money } from './payments.api';

/** Refund a captured payment. The server re-checks the password and the refundable amount;
 * the refund completes when the gateway's verified webhook arrives. */
@Component({
  selector: 'adm-refund-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatButton, MatError, MatFormField, MatHint, MatLabel, MatInput, MatRadioButton, MatRadioGroup],
  template: `
    <h2 mat-dialog-title>Refund payment</h2>
    <form [formGroup]="form" (ngSubmit)="submit()">
      <mat-dialog-content class="content">
        <p class="adm-muted">Refundable now: <strong>{{ fmt(available) }}</strong>. The status updates when {{ tx.gateway }} confirms the refund.</p>
        <mat-radio-group formControlName="kind" class="kinds" aria-label="Refund type">
          <mat-radio-button value="full">Full ({{ fmt(available) }})</mat-radio-button>
          <mat-radio-button value="partial">Partial</mat-radio-button>
        </mat-radio-group>
        @if (form.controls.kind.value === 'partial') {
          <mat-form-field>
            <mat-label>Amount ({{ tx.currency }})</mat-label>
            <input matInput type="number" formControlName="amount" min="0.01" [max]="available / 100" step="0.01" />
            <mat-error>Enter an amount up to {{ fmt(available) }}.</mat-error>
          </mat-form-field>
        }
        <mat-form-field>
          <mat-label>Reason</mat-label>
          <input matInput formControlName="reason" maxlength="200" />
          <mat-hint>Shown in the transaction history.</mat-hint>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Your password</mat-label>
          <input matInput type="password" formControlName="password" autocomplete="current-password" />
          <mat-hint>Refunds need you to confirm your password.</mat-hint>
          <mat-error>Enter your password.</mat-error>
        </mat-form-field>
        @if (error()) { <p class="err" role="alert">{{ error() }}</p> }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" (click)="ref.close()">Cancel</button>
        <button mat-flat-button type="submit" class="danger" [disabled]="busy()">Refund</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    .content { display: grid; gap: 4px; min-width: min(400px, 80vw); }
    .kinds { display: flex; gap: 16px; margin-bottom: 8px; }
    .err { margin: 0; padding: 8px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
    .danger { --mat-button-filled-container-color: var(--adm-error); --mat-button-filled-label-text-color: #fff; }
  `,
})
export class RefundDialog {
  protected readonly tx = inject<TransactionDetail>(MAT_DIALOG_DATA);
  protected readonly ref = inject(MatDialogRef<RefundDialog, boolean>);
  private readonly api = inject(PaymentsApi);
  protected readonly available =
    (this.tx.capturedAmount || 0) - (this.tx.refundedAmount || 0) - (this.tx.refunds ?? []).filter((r) => r.status === 'pending').reduce((a, r) => a + r.amount, 0);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly form = new FormGroup({
    kind: new FormControl<'full' | 'partial'>('full', { nonNullable: true }),
    amount: new FormControl<number | null>(null, [Validators.min(0.01), Validators.max(this.available / 100)]),
    reason: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(200)] }),
    password: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
  });

  protected fmt(minor: number): string {
    return money(minor, this.tx.currency);
  }

  async submit(): Promise<void> {
    const v = this.form.getRawValue();
    if (this.form.invalid || (v.kind === 'partial' && !v.amount)) {
      this.form.markAllAsTouched();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      await this.api.refund(this.tx.id, { amount: v.kind === 'partial' ? Math.round(Number(v.amount) * 100) : undefined, reason: v.reason, password: v.password });
      this.ref.close(true);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'The refund could not be started.');
    } finally {
      this.busy.set(false);
    }
  }
}
