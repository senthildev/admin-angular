import { Component, inject } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';

export interface ReauthOptions {
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  needCode?: boolean;
}

/** Password (and optionally a 2FA/recovery code) for sensitive security actions. */
@Component({
  selector: 'adm-reauth-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatHint, MatInput],
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <form [formGroup]="form" (ngSubmit)="submit()">
      <mat-dialog-content>
        <p class="msg">{{ data.message }}</p>
        <mat-form-field>
          <mat-label>Current password</mat-label>
          <input matInput type="password" formControlName="password" autocomplete="current-password" />
        </mat-form-field>
        @if (data.needCode) {
          <mat-form-field>
            <mat-label>Authenticator or recovery code</mat-label>
            <input matInput formControlName="code" autocomplete="one-time-code" />
            <mat-hint>6 digits from your app, or a recovery code.</mat-hint>
          </mat-form-field>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="submit" [class.danger]="data.danger" [disabled]="form.invalid">{{ data.confirmLabel }}</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `.msg { color: var(--adm-text-muted); margin-top: 0; } mat-form-field { width: 100%; }
    .danger { --mat-button-filled-container-color: var(--adm-error); --mat-button-filled-label-text-color: #fff; }`,
})
export class ReauthDialog {
  protected readonly data = inject<ReauthOptions>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<ReauthDialog>);
  protected readonly form = new FormGroup({
    password: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    code: new FormControl('', { nonNullable: true, validators: this.data.needCode ? [Validators.required, Validators.minLength(6)] : [] }),
  });

  protected submit(): void {
    if (this.form.valid) this.ref.close(this.form.getRawValue());
  }
}
