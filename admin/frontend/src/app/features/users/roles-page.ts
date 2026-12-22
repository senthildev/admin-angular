import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MAT_DIALOG_DATA, MatDialog, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatError, MatFormField, MatHint, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatTooltip } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { Role, UsersApi } from './users-api';

/** Create or edit a role's name, description and rank (permissions are edited in the matrix). */
@Component({
  selector: 'adm-role-dialog',
  imports: [ReactiveFormsModule, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatFormField, MatLabel, MatError, MatHint, MatInput],
  template: `
    <h2 mat-dialog-title>{{ data.role ? 'Edit role' : 'New role' }}</h2>
    <form [formGroup]="form" (ngSubmit)="save()">
      <mat-dialog-content>
        <mat-form-field>
          <mat-label>Name</mat-label>
          <input matInput formControlName="name" maxlength="60" />
          <mat-error>Enter a name.</mat-error>
        </mat-form-field>
        @if (!data.role) {
          <mat-form-field>
            <mat-label>Role ID</mat-label>
            <input matInput formControlName="id" class="adm-mono" />
            <mat-hint>Lowercase letters, digits and underscores. Permanent.</mat-hint>
            <mat-error>Use 2–40 lowercase letters, digits or underscores, starting with a letter.</mat-error>
          </mat-form-field>
        }
        <mat-form-field>
          <mat-label>Description</mat-label>
          <textarea matInput formControlName="description" rows="2" maxlength="300"></textarea>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Rank</mat-label>
          <input matInput type="number" formControlName="rank" min="1" [max]="data.maxRank - 1" />
          <mat-hint>Higher ranks can manage lower ranks. Must be below yours ({{ data.maxRank }}).</mat-hint>
          <mat-error>Choose 1–{{ data.maxRank - 1 }}.</mat-error>
        </mat-form-field>
        @if (error()) { <p class="err" role="alert">{{ error() }}</p> }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="submit" [disabled]="busy()">{{ data.role ? 'Save' : 'Create role' }}</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `.err { padding: 10px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }`,
})
export class RoleDialog {
  protected readonly data = inject<{ role?: Role; maxRank: number }>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<RoleDialog, Role>);
  private readonly api = inject(UsersApi);
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly form = new FormGroup({
    name: new FormControl(this.data.role?.name ?? '', { nonNullable: true, validators: [Validators.required, Validators.maxLength(60)] }),
    id: new FormControl('', { nonNullable: true, validators: this.data.role ? [] : [Validators.required, Validators.pattern(/^[a-z][a-z0-9_]{1,39}$/)] }),
    description: new FormControl(this.data.role?.description ?? '', { nonNullable: true }),
    rank: new FormControl(this.data.role?.rank ?? 10, { nonNullable: true, validators: [Validators.required, Validators.min(1), Validators.max(Math.min(99, this.data.maxRank - 1))] }),
  });

  constructor() {
    if (!this.data.role) {
      this.form.controls.name.valueChanges.subscribe((n) => {
        if (!this.form.controls.id.dirty) this.form.controls.id.setValue(n.toLowerCase().trim().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40));
      });
    }
  }

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const v = this.form.getRawValue();
    this.busy.set(true);
    this.error.set('');
    try {
      const saved = this.data.role
        ? await this.api.updateRole(this.data.role.id, { name: v.name, description: v.description, rank: v.rank })
        : await this.api.createRole({ id: v.id, name: v.name, description: v.description, rank: v.rank, permissions: ['dashboard.view', 'profile.view', 'profile.edit', 'security.view', 'security.edit'] });
      this.ref.close(saved);
    } catch (e) {
      this.error.set(e instanceof ApiError ? e.message : 'Could not save the role.');
    } finally {
      this.busy.set(false);
    }
  }
}

@Component({
  selector: 'adm-roles-page',
  imports: [RouterLink, MatButton, MatIconButton, MatIcon, MatTooltip, PageHeader, StatusChip, StateView],
  template: `
    <adm-page-header title="Roles" subtitle="Who can do what in the console. Permissions are edited in the matrix.">
      <ng-container actions>
        <a mat-stroked-button routerLink="/users/permissions"><mat-icon>rule</mat-icon> Permission matrix</a>
        @if (auth.can('roles.create')) {
          <button mat-flat-button type="button" (click)="edit()"><mat-icon>add</mat-icon> New role</button>
        }
      </ng-container>
    </adm-page-header>
    @if (loading()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" /></div>
    } @else {
      <div class="grid">
        @for (r of roles(); track r.id) {
          <article class="adm-card role">
            <header>
              <span class="role__icon"><mat-icon>{{ r.id === 'super_admin' ? 'shield_person' : r.system ? 'badge' : 'person_pin' }}</mat-icon></span>
              <div class="role__title">
                <h2>{{ r.name }}</h2>
                <span class="adm-mono adm-muted">{{ r.id }}</span>
              </div>
              <div class="role__actions">
                @if (r.editable && auth.can('roles.edit')) {
                  <button mat-icon-button type="button" (click)="edit(r)" [attr.aria-label]="'Edit ' + r.name" matTooltip="Edit"><mat-icon>edit</mat-icon></button>
                }
                @if (auth.can('roles.delete') && !r.system) {
                  <button mat-icon-button type="button" (click)="remove(r)" [attr.aria-label]="'Delete ' + r.name" matTooltip="Delete"><mat-icon>delete</mat-icon></button>
                }
              </div>
            </header>
            <p class="adm-muted desc">{{ r.description || 'No description.' }}</p>
            <div class="meta">
              <span><mat-icon>group</mat-icon>{{ r.userCount }} {{ r.userCount === 1 ? 'user' : 'users' }}</span>
              <span><mat-icon>key</mat-icon>{{ r.permissions.length }} permissions</span>
              <span><mat-icon>military_tech</mat-icon>Rank {{ r.rank }}</span>
            </div>
            <footer>
              @if (r.protected) { <adm-status-chip status="protected" label="Protected" tone="warning" /> }
              @if (r.system) { <adm-status-chip status="system" label="System role" tone="neutral" /> }
              @if (!r.editable) { <span class="adm-muted small">Read-only for you</span> }
              <a class="link" routerLink="/users/permissions" [queryParams]="{ role: r.id }">Permissions</a>
            </footer>
          </article>
        }
      </div>
    }
  `,
  styles: `
    :host { display: grid; gap: var(--adm-gap); grid-template-columns: minmax(0, 1fr); min-width: 0; }
    .grid { display: grid; gap: var(--adm-gap); grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); }
    .role { display: grid; gap: 12px; padding: 18px; align-content: start; }
    header { display: flex; gap: 12px; align-items: center; }
    .role__icon { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 12px; background: var(--adm-primary-soft); color: var(--adm-primary-strong); flex: none; }
    .role__title { flex: 1; min-width: 0; display: grid; h2 { margin: 0; font-size: 16px; } span { font-size: 12px; } }
    .role__actions { display: flex; }
    .desc { margin: 0; min-height: 40px; }
    .meta { display: flex; flex-wrap: wrap; gap: 14px; font-size: 13px; color: var(--adm-text-muted);
      span { display: inline-flex; gap: 4px; align-items: center; } mat-icon { font-size: 18px; width: 18px; height: 18px; } }
    footer { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding-top: 10px; border-top: 1px solid var(--adm-border); }
    .small { font-size: 12px; }
    .link { margin-left: auto; font-weight: 600; font-size: 13px; }
  `,
})
export class RolesPage {
  private readonly api = inject(UsersApi);
  private readonly dialog = inject(MatDialog);
  private readonly confirm = inject(ConfirmService);
  private readonly notify = inject(NotifyService);
  protected readonly auth = inject(AuthService);
  protected readonly roles = signal<Role[]>([]);
  protected readonly yourRank = signal(0);
  protected readonly loading = signal(true);
  protected readonly error = signal('');

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const r = await this.api.roles();
      this.roles.set(r.items);
      this.yourRank.set(r.yourRank);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Could not load roles.');
    } finally {
      this.loading.set(false);
    }
  }

  async edit(role?: Role): Promise<void> {
    const ref = this.dialog.open(RoleDialog, { data: { role, maxRank: this.auth.me()?.role === 'super_admin' ? 100 : this.yourRank() }, width: '480px', maxWidth: 'calc(100vw - 24px)' });
    if (await firstValueFrom(ref.afterClosed())) {
      this.notify.success(role ? 'Role updated.' : 'Role created. Set its permissions in the matrix.');
      void this.load();
    }
  }

  async remove(role: Role): Promise<void> {
    if (role.userCount) {
      this.notify.error(new Error(`Move the ${role.userCount} users with this role to another role first.`));
      return;
    }
    const ok = await this.confirm.ask({ title: `Delete ${role.name}?`, message: 'This role will no longer be available.', confirmLabel: 'Delete', danger: true });
    if (!ok.confirmed) return;
    try {
      await this.api.deleteRole(role.id);
      this.notify.success('Role deleted.');
      void this.load();
    } catch (e) {
      this.notify.error(e);
    }
  }
}
