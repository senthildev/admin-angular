import { Component, Injectable, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialog, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';

export interface ConfirmOptions {
  title: string;
  message: string;
  confirmLabel?: string;
  /** Destructive actions use the error colour. */
  danger?: boolean;
  /** Require the user to type this word to confirm (e.g. "DELETE"). */
  typeToConfirm?: string;
  /** Ask for the account password (re-authentication for sensitive actions). */
  requirePassword?: boolean;
}

export interface ConfirmResult {
  confirmed: boolean;
  password?: string;
}

@Component({
  selector: 'adm-confirm-dialog',
  imports: [FormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatInput],
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <mat-dialog-content>
      <p class="msg">{{ data.message }}</p>
      @if (data.typeToConfirm) {
        <mat-form-field appearance="outline">
          <mat-label>Type {{ data.typeToConfirm }} to confirm</mat-label>
          <input matInput [(ngModel)]="typed" autocomplete="off" />
        </mat-form-field>
      }
      @if (data.requirePassword) {
        <mat-form-field appearance="outline">
          <mat-label>Your password</mat-label>
          <input matInput type="password" [(ngModel)]="password" autocomplete="current-password" />
        </mat-form-field>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button [mat-dialog-close]="{ confirmed: false }">Cancel</button>
      <button mat-flat-button [class.danger]="data.danger" [disabled]="!ready()" [mat-dialog-close]="{ confirmed: true, password }">
        {{ data.confirmLabel || 'Confirm' }}
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .msg { white-space: pre-line; color: var(--adm-text-muted); margin-top: 0; }
    .danger { --mat-button-filled-container-color: var(--adm-error); --mat-button-filled-label-text-color: #fff; }
  `,
})
export class ConfirmDialog {
  protected readonly data = inject<ConfirmOptions>(MAT_DIALOG_DATA);
  protected typed = '';
  protected password = '';
  protected ready(): boolean {
    return (!this.data.typeToConfirm || this.typed.trim() === this.data.typeToConfirm) && (!this.data.requirePassword || this.password.length > 0);
  }
}

@Injectable({ providedIn: 'root' })
export class ConfirmService {
  private readonly dialog = inject(MatDialog);

  async ask(options: ConfirmOptions): Promise<ConfirmResult> {
    const ref = this.dialog.open(ConfirmDialog, { data: options, width: '440px', maxWidth: 'calc(100vw - 32px)', autoFocus: 'dialog' });
    return ((await firstValueFrom(ref.afterClosed())) as ConfirmResult | undefined) ?? { confirmed: false };
  }
}
