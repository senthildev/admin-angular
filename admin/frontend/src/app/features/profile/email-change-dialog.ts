import { Component, inject } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatError, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';

/** Asks for the new email and the current password (re-authentication). */
@Component({
  selector: 'adm-email-change-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatError, MatHint, MatInput],
  template: `
    <h2 mat-dialog-title>Change email</h2>
    <form [formGroup]="form" (ngSubmit)="submit()">
      <mat-dialog-content>
        <p class="msg">We'll send a confirmation link to the new address. {{ data.current }} stays active until you open it.</p>
        <mat-form-field>
          <mat-label>New email</mat-label>
          <input matInput type="email" formControlName="email" autocomplete="email" />
          <mat-error>Enter a valid email address.</mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Current password</mat-label>
          <input matInput type="password" formControlName="password" autocomplete="current-password" />
          <mat-hint>Confirms it's really you.</mat-hint>
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="submit" [disabled]="form.invalid">Send link</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `.msg { color: var(--adm-text-muted); margin-top: 0; } mat-form-field { width: 100%; }`,
})
export class EmailChangeDialog {
  protected readonly data = inject<{ current: string }>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<EmailChangeDialog>);
  protected readonly form = new FormGroup({
    email: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.email] }),
    password: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
  });

  protected submit(): void {
    if (this.form.valid) this.ref.close(this.form.getRawValue());
  }
}
