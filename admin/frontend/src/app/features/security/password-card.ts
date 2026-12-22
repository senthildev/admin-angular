import { Component, inject, input, output, signal } from '@angular/core';
import { AbstractControl, FormControl, FormGroup, ReactiveFormsModule, ValidationErrors, Validators } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatError, MatHint, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatCheckbox } from '@angular/material/checkbox';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { SHARED_STYLES, passwordStrength } from './security.models';

function strong(c: AbstractControl): ValidationErrors | null {
  const v = String(c.value ?? '');
  return v.length >= 12 && /[A-Z]/.test(v) && /[a-z]/.test(v) && /\d/.test(v) && /[^A-Za-z0-9]/.test(v) ? null : { weak: true };
}

@Component({
  selector: 'adm-password-card',
  imports: [ReactiveFormsModule, DatePipe, MatButton, MatIconButton, MatFormField, MatLabel, MatError, MatHint, MatSuffix, MatInput, MatIcon, MatCheckbox],
  template: `
    <section class="adm-card">
      <div class="adm-card__head"><h2>Password</h2>
        <span class="adm-muted small">Last changed: {{ (changedAt() | date: 'd MMM y, h:mm a') || 'never' }}</span></div>
      <form class="adm-card__body body" [formGroup]="form" (ngSubmit)="submit()">
        <mat-form-field>
          <mat-label>Current password</mat-label>
          <input matInput [type]="show() ? 'text' : 'password'" formControlName="current" autocomplete="current-password" />
          <button mat-icon-button matSuffix type="button" (click)="show.set(!show())" [attr.aria-label]="show() ? 'Hide passwords' : 'Show passwords'">
            <mat-icon>{{ show() ? 'visibility_off' : 'visibility' }}</mat-icon>
          </button>
        </mat-form-field>
        <div class="adm-form-grid">
          <mat-form-field>
            <mat-label>New password</mat-label>
            <input matInput [type]="show() ? 'text' : 'password'" formControlName="next" autocomplete="new-password" />
            <mat-hint>{{ strength().label }}</mat-hint>
            <mat-error>12+ characters with upper and lower case, a number and a symbol.</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Confirm new password</mat-label>
            <input matInput [type]="show() ? 'text' : 'password'" formControlName="confirm" autocomplete="new-password" />
            @if (mismatch()) { <mat-hint class="warn">The passwords don't match.</mat-hint> }
          </mat-form-field>
        </div>
        <div class="meter" aria-hidden="true"><span [style.width.%]="strength().score * 20" [attr.data-score]="strength().score"></span></div>
        <mat-checkbox formControlName="signOut">Sign out my other sessions</mat-checkbox>
        <div class="row">
          <button mat-button type="button" (click)="resetEmail()" [disabled]="busy()">Email me a reset link instead</button>
          <span class="adm-spacer"></span>
          <button mat-flat-button type="submit" [disabled]="busy() || !canEdit()">Update password</button>
        </div>
      </form>
    </section>
  `,
  styles: SHARED_STYLES + `
    .meter { height: 6px; border-radius: 3px; background: var(--adm-border); overflow: hidden; }
    .meter span { display: block; height: 100%; background: var(--adm-error); transition: width 200ms; }
    .meter span[data-score='3'] { background: var(--adm-warning); }
    .meter span[data-score='4'], .meter span[data-score='5'] { background: var(--adm-success); }
    .warn { color: var(--adm-error); }
  `,
})
export class PasswordCard {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  readonly changedAt = input<string | null>(null);
  readonly canEdit = input(true);
  readonly changed = output<void>();
  protected readonly show = signal(false);
  protected readonly busy = signal(false);
  protected readonly strength = signal(passwordStrength(''));
  protected readonly form = new FormGroup({
    current: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    next: new FormControl('', { nonNullable: true, validators: [Validators.required, strong] }),
    confirm: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    signOut: new FormControl(true, { nonNullable: true }),
  });

  constructor() {
    this.form.controls.next.valueChanges.subscribe((v) => this.strength.set(passwordStrength(v)));
  }

  protected mismatch(): boolean {
    const { next, confirm } = this.form.getRawValue();
    return !!confirm && next !== confirm;
  }

  async submit(): Promise<void> {
    if (this.form.invalid || this.mismatch()) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    this.busy.set(true);
    try {
      const r = await this.api.post<{ signedOutSessions: number }>('/security/password', {
        currentPassword: v.current, newPassword: v.next, signOutOtherSessions: v.signOut,
      });
      this.form.reset({ current: '', next: '', confirm: '', signOut: true });
      this.notify.success(r.signedOutSessions ? `Password updated. Signed out ${r.signedOutSessions} other session(s).` : 'Password updated.');
      this.changed.emit();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async resetEmail(): Promise<void> {
    try {
      const r = await this.api.post<{ message: string }>('/security/password/reset-email');
      this.notify.success(r.message);
    } catch (err) {
      this.notify.error(err);
    }
  }
}
