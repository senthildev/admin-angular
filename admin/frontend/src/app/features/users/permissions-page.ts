import { Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatSelect } from '@angular/material/select';
import { MatOption } from '@angular/material/core';
import { MatIcon } from '@angular/material/icon';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { ApiError } from '../../core/models/api.models';
import { PermissionModule, Role, UsersApi } from './users-api';

const ACTIONS = ['view', 'create', 'edit', 'delete', 'export', 'publish', 'manage_settings'] as const;
const LABELS: Record<string, string> = { view: 'View', create: 'Create', edit: 'Edit', delete: 'Delete', export: 'Export', publish: 'Publish', manage_settings: 'Manage settings' };

/** Modules × actions matrix for one role. The API rejects grants above your own permissions. */
@Component({
  selector: 'adm-permissions-page',
  imports: [RouterLink, MatButton, MatCheckbox, MatFormField, MatLabel, MatSelect, MatOption, MatIcon, PageHeader, StateView],
  template: `
    <adm-page-header title="Permissions" subtitle="Choose a role, then tick what it can do. Changes apply when users next sign in.">
      <ng-container actions>
        <a mat-stroked-button routerLink="/users/roles"><mat-icon>badge</mat-icon> Roles</a>
      </ng-container>
    </adm-page-header>

    @if (loading()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" /></div>
    } @else {
      <section class="adm-card">
        <div class="head">
          <mat-form-field class="picker">
            <mat-label>Role</mat-label>
            <mat-select [value]="roleId()" (selectionChange)="select($event.value)">
              @for (r of roles(); track r.id) { <mat-option [value]="r.id">{{ r.name }}</mat-option> }
            </mat-select>
          </mat-form-field>
          @if (role(); as r) {
            <p class="adm-muted note">
              @if (!canEdit()) {
                <mat-icon>lock</mat-icon>
                {{ r.id === 'super_admin' ? 'Super Admin always has every permission.' : 'You can view this role but not change it (it ranks at or above yours, or holds permissions you lack).' }}
              } @else {
                {{ selected().size }} of {{ allCount() }} permissions selected.
              }
            </p>
          }
          <span class="adm-spacer"></span>
          @if (canEdit()) {
            <button mat-button type="button" (click)="reset()" [disabled]="!dirty() || busy()">Discard</button>
            <button mat-flat-button type="button" (click)="save()" [disabled]="!dirty() || busy()">Save permissions</button>
          }
        </div>
        <div class="adm-table-wrap">
          <table class="matrix">
            <thead>
              <tr>
                <th scope="col">Module</th>
                @for (a of actions; track a) { <th scope="col">{{ labels[a] }}</th> }
                <th scope="col"><span class="visually-hidden">Module controls</span></th>
              </tr>
            </thead>
            <tbody>
              @for (m of modules(); track m.id) {
                <tr>
                  <th scope="row">{{ m.label }}</th>
                  @for (a of actions; track a) {
                    <td>
                      @if (m.actions.includes(a)) {
                        <mat-checkbox [checked]="selected().has(m.id + '.' + a)" [disabled]="!canEdit() || !grantable(m.id + '.' + a)"
                          (change)="toggle(m.id + '.' + a, $event.checked)" [attr.aria-label]="m.label + ': ' + labels[a]" />
                      } @else {
                        <span class="na" aria-hidden="true">—</span>
                      }
                    </td>
                  }
                  <td class="row-actions">
                    @if (canEdit()) {
                      <button mat-button type="button" (click)="setModule(m, true)">All</button>
                      <button mat-button type="button" (click)="setModule(m, false)">Clear</button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>
    }
  `,
  styles: `
    :host { display: grid; gap: var(--adm-gap); grid-template-columns: minmax(0, 1fr); min-width: 0; }
    .head { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 16px 20px; border-bottom: 1px solid var(--adm-border); }
    .picker { width: 260px; }
    .note { display: flex; gap: 6px; align-items: center; margin: 0; max-width: 520px; mat-icon { font-size: 18px; width: 18px; height: 18px; } }
    .matrix { width: 100%; min-width: 860px; border-collapse: collapse; }
    .matrix th, .matrix td { padding: 6px 10px; border-bottom: 1px solid var(--adm-border); text-align: center; }
    .matrix thead th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--adm-text-muted); font-weight: 600; padding: 12px 10px; }
    .matrix tbody th { text-align: left; font-weight: 600; padding-left: 20px; white-space: nowrap; }
    .matrix tbody tr:hover { background: var(--adm-hover); }
    .na { color: var(--adm-border); }
    .row-actions { white-space: nowrap; text-align: right; padding-right: 16px; }
  `,
})
export class PermissionsPage {
  private readonly api = inject(UsersApi);
  private readonly notify = inject(NotifyService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);
  protected readonly actions = ACTIONS;
  protected readonly labels = LABELS;

  protected readonly modules = signal<PermissionModule[]>([]);
  protected readonly roles = signal<Role[]>([]);
  protected readonly roleId = signal('');
  protected readonly selected = signal<Set<string>>(new Set());
  protected readonly loading = signal(true);
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  protected readonly role = computed(() => this.roles().find((r) => r.id === this.roleId()) ?? null);
  protected readonly canEdit = computed(() => !!this.role()?.editable && this.auth.can('roles.edit'));
  protected readonly allCount = computed(() => this.modules().reduce((n, m) => n + m.actions.length, 0));
  protected readonly dirty = computed(() => {
    const r = this.role();
    if (!r) return false;
    const a = this.selected();
    return a.size !== r.permissions.length || r.permissions.some((p) => !a.has(p));
  });

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const [cat, roles] = await Promise.all([this.api.permissions(), this.api.roles()]);
      this.modules.set(cat.modules);
      this.roles.set(roles.items);
      const wanted = this.route.snapshot.queryParamMap.get('role');
      this.select(roles.items.find((r) => r.id === wanted)?.id ?? roles.items.find((r) => r.editable)?.id ?? roles.items[0]?.id ?? '');
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Could not load permissions.');
    } finally {
      this.loading.set(false);
    }
  }

  protected select(id: string): void {
    this.roleId.set(id);
    this.reset();
    void this.router.navigate([], { queryParams: { role: id }, replaceUrl: true });
  }

  protected reset(): void {
    this.selected.set(new Set(this.role()?.permissions ?? []));
  }

  /** You can only grant permissions you hold yourself. */
  protected grantable(p: string): boolean {
    return this.auth.me()?.role === 'super_admin' || this.auth.can(p) || this.selected().has(p);
  }

  protected toggle(p: string, on: boolean): void {
    const next = new Set(this.selected());
    if (on) next.add(p);
    else next.delete(p);
    this.selected.set(next);
  }

  protected setModule(m: PermissionModule, on: boolean): void {
    const next = new Set(this.selected());
    for (const a of m.actions) {
      const p = `${m.id}.${a}`;
      if (on && this.grantable(p)) next.add(p);
      if (!on) next.delete(p);
    }
    this.selected.set(next);
  }

  async save(): Promise<void> {
    const r = this.role();
    if (!r) return;
    this.busy.set(true);
    try {
      const updated = await this.api.updateRole(r.id, { permissions: [...this.selected()] });
      this.roles.update((list) => list.map((x) => (x.id === r.id ? { ...x, permissions: updated.permissions } : x)));
      this.reset();
      this.notify.success(`Permissions saved for ${r.name}.`);
    } catch (e) {
      this.notify.error(e instanceof ApiError ? e : new Error('Could not save permissions.'));
    } finally {
      this.busy.set(false);
    }
  }
}
