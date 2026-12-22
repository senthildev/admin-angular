import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatError, MatFormField, MatHint, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect } from '@angular/material/select';
import { MatOption } from '@angular/material/core';
import { MatSlideToggle } from '@angular/material/slide-toggle';
import { MatIcon } from '@angular/material/icon';
import { ApiError } from '../../core/models/api.models';
import { AdminUser, GENDERS, Role, UsersApi } from './users-api';

export interface UserFormData {
  user?: AdminUser;
  roles: Role[];
}

/** Anything except @ (read as an email at sign-in) and / ; stored lower-case by the API. */
const USERNAME = /^[^@/]+$/;
const PHONE = /^\+?[0-9 ()-]{6,24}$/;

/** Create or edit a user. Duplicate email/username/phone errors come back from the API per field. */
@Component({
  selector: 'adm-user-form-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatError, MatHint, MatInput, MatSelect, MatOption, MatSlideToggle, MatIcon],
  template: `
    <h2 mat-dialog-title>{{ data.user ? 'Edit user' : 'Add user' }}</h2>
    <form [formGroup]="form" (ngSubmit)="save()">
      <mat-dialog-content>
        <div class="adm-form-grid">
          <mat-form-field class="span-2">
            <mat-label>Full name</mat-label>
            <input matInput formControlName="displayName" autocomplete="off" />
            <mat-error>{{ err('displayName', 'Enter a name.') }}</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Email</mat-label>
            <input matInput type="email" formControlName="email" autocomplete="off" />
            @if (data.user) { <mat-hint>Changing it marks the email as unverified.</mat-hint> }
            <mat-error>{{ err('email', 'Enter a valid email.') }}</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Username</mat-label>
            <input matInput formControlName="username" autocomplete="off" />
            <mat-error>{{ err('username', 'A username can\'t contain @ or /.') }}</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Phone number</mat-label>
            <input matInput type="tel" formControlName="phone" placeholder="+91 98765 43210" autocomplete="off" />
            <mat-hint>Include the country code.</mat-hint>
            <mat-error>{{ err('phone', 'Enter a valid phone number.') }}</mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Gender</mat-label>
            <mat-select formControlName="gender">
              <mat-option value="">Not specified</mat-option>
              @for (g of genders; track g.value) { <mat-option [value]="g.value">{{ g.label }}</mat-option> }
            </mat-select>
          </mat-form-field>
          @if (!data.user) {
            <mat-form-field>
              <mat-label>Role</mat-label>
              <mat-select formControlName="role">
                @for (r of data.roles; track r.id) { <mat-option [value]="r.id">{{ r.name }}</mat-option> }
              </mat-select>
              <mat-error>{{ err('role', 'Choose a role.') }}</mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Status</mat-label>
              <mat-select formControlName="status">
                <mat-option value="active">Active</mat-option>
                <mat-option value="inactive">Inactive</mat-option>
              </mat-select>
            </mat-form-field>
            <div class="span-2 invite">
              <mat-slide-toggle [checked]="invite()" (change)="invite.set($event.checked)">Email an invite to set their own password</mat-slide-toggle>
            </div>
            @if (!invite()) {
              <mat-form-field class="span-2">
                <mat-label>Temporary password</mat-label>
                <input matInput type="password" formControlName="password" autocomplete="new-password" />
                <mat-hint>12+ characters with upper and lower case, a number and a symbol.</mat-hint>
                <mat-error>{{ err('password', 'Use 12+ characters with upper and lower case, a number and a symbol.') }}</mat-error>
              </mat-form-field>
            }
          }
        </div>
        @if (error()) { <p class="form-err" role="alert"><mat-icon>error</mat-icon>{{ error() }}</p> }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="submit" [disabled]="busy()">{{ data.user ? 'Save changes' : 'Create user' }}</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    .invite { padding: 4px 0 12px; }
    .form-err { display: flex; gap: 8px; align-items: center; padding: 10px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
  `,
})
export class UserFormDialog {
  protected readonly data = inject<UserFormData>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<UserFormDialog, AdminUser>);
  private readonly api = inject(UsersApi);
  protected readonly genders = GENDERS;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly invite = signal(true);
  private readonly serverErrors = signal<Record<string, string>>({});

  protected readonly form = new FormGroup({
    displayName: new FormControl(this.data.user?.displayName ?? '', { nonNullable: true, validators: [Validators.required, Validators.maxLength(100)] }),
    email: new FormControl(this.data.user?.email ?? '', { nonNullable: true, validators: [Validators.required, Validators.email] }),
    username: new FormControl(this.data.user?.username ?? '', { nonNullable: true, validators: [Validators.pattern(USERNAME), Validators.maxLength(50)] }),
    phone: new FormControl(this.data.user?.phone ?? '', { nonNullable: true, validators: [Validators.pattern(PHONE)] }),
    gender: new FormControl<string>(this.data.user?.gender ?? '', { nonNullable: true }),
    role: new FormControl(this.data.user?.role ?? 'user', { nonNullable: true, validators: [Validators.required] }),
    status: new FormControl(this.data.user?.status ?? 'active', { nonNullable: true }),
    password: new FormControl('', { nonNullable: true }),
  });

  protected err(field: string, fallback: string): string {
    return this.serverErrors()[field] ?? fallback;
  }

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    const body: Record<string, unknown> = {
      displayName: v.displayName.trim(), email: v.email.trim().toLowerCase(), username: v.username.trim().toLowerCase(),
      phone: v.phone.trim(), gender: v.gender,
    };
    if (!this.data.user) Object.assign(body, { role: v.role, status: v.status, password: this.invite() ? '' : v.password });
    this.busy.set(true);
    this.error.set('');
    try {
      const saved = this.data.user ? await this.api.update(this.data.user.id, body) : await this.api.create(body);
      this.ref.close(saved);
    } catch (e) {
      if (e instanceof ApiError) {
        const fields = e.fieldErrors();
        this.serverErrors.set(fields);
        for (const [f, msg] of Object.entries(fields)) {
          const c = this.form.get(f);
          if (c) {
            c.setErrors({ server: msg });
            c.markAsTouched();
          }
        }
        this.error.set(Object.keys(fields).length ? '' : e.message);
      } else {
        this.error.set('Could not save the user.');
      }
    } finally {
      this.busy.set(false);
    }
  }
}

/** Pick a role (used for single and bulk role assignment). */
@Component({
  selector: 'adm-role-picker-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatSelect, MatOption],
  template: `
    <h2 mat-dialog-title>Assign role</h2>
    <mat-dialog-content>
      <p class="adm-muted">{{ data.subject }}</p>
      <mat-form-field>
        <mat-label>Role</mat-label>
        <mat-select [formControl]="role">
          @for (r of data.roles; track r.id) {
            <mat-option [value]="r.id">{{ r.name }} <span class="adm-muted">· rank {{ r.rank }}</span></mat-option>
          }
        </mat-select>
      </mat-form-field>
      <p class="adm-muted small">The user is signed out so the new permissions apply on their next sign-in.</p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button mat-dialog-close>Cancel</button>
      <button mat-flat-button [disabled]="!role.value" [mat-dialog-close]="role.value">Assign</button>
    </mat-dialog-actions>
  `,
  styles: `.small { font-size: 12.5px; }`,
})
export class RolePickerDialog {
  protected readonly data = inject<{ roles: Role[]; current?: string; subject: string }>(MAT_DIALOG_DATA);
  protected readonly role = new FormControl(this.data.current ?? '', { nonNullable: true });
}

/** Compose an in-app notification for one user. */
@Component({
  selector: 'adm-notify-user-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatInput],
  template: `
    <h2 mat-dialog-title>Send notification</h2>
    <form [formGroup]="form">
      <mat-dialog-content>
        <p class="adm-muted">To {{ data.name }}. It appears in their notification centre.</p>
        <mat-form-field><mat-label>Title</mat-label><input matInput formControlName="title" maxlength="120" /></mat-form-field>
        <mat-form-field><mat-label>Message</mat-label><textarea matInput formControlName="body" rows="4" maxlength="500"></textarea></mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="button" [disabled]="form.invalid" [mat-dialog-close]="form.getRawValue()">Send</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class NotifyUserDialog {
  protected readonly data = inject<{ name: string }>(MAT_DIALOG_DATA);
  protected readonly form = new FormGroup({
    title: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(120)] }),
    body: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(500)] }),
  });
}
