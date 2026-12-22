import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { SelectionModel } from '@angular/cdk/collections';
import { MatTableModule } from '@angular/material/table';
import { MatSort, MatSortHeader, Sort } from '@angular/material/sort';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatDivider } from '@angular/material/divider';
import { MatFormField, MatLabel, MatPrefix, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect } from '@angular/material/select';
import { MatOption, provideNativeDateAdapter } from '@angular/material/core';
import { MatDatepickerToggle, MatDateRangeInput, MatDateRangePicker, MatEndDate, MatStartDate } from '@angular/material/datepicker';
import { MatDialog } from '@angular/material/dialog';
import { MatTooltip } from '@angular/material/tooltip';
import { MatProgressBar } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { debounceTime } from 'rxjs/operators';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StatCard } from '../../shared/components/stat-card';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ListParams } from '../../core/models/api.models';
import { AdminUser, GENDERS, Role, UserSummary, UsersApi, genderLabel, saveBlob } from './users-api';
import { NotifyUserDialog, RolePickerDialog, UserFormDialog } from './user-dialogs';
import { UserAvatar } from './user-avatar';

function isoDate(d: Date | null): string {
  if (!d) return '';
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

@Component({
  selector: 'adm-users-page',
  imports: [
    DatePipe, ReactiveFormsModule, RouterLink, MatTableModule, MatSort, MatSortHeader, MatPaginator, MatCheckbox, MatButton, MatIconButton,
    MatIcon, MatMenu, MatMenuItem, MatMenuTrigger, MatDivider, MatFormField, MatLabel, MatPrefix, MatSuffix, MatInput, MatSelect, MatOption,
    MatDatepickerToggle, MatDateRangeInput, MatDateRangePicker, MatStartDate, MatEndDate, MatTooltip, MatProgressBar,
    PageHeader, StatCard, StatusChip, StateView, UserAvatar,
  ],
  providers: [provideNativeDateAdapter()],
  templateUrl: './users-page.html',
  styleUrl: './users-page.scss',
})
export class UsersPage {
  private readonly api = inject(UsersApi);
  private readonly dialog = inject(MatDialog);
  private readonly confirm = inject(ConfirmService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);

  protected readonly genders = GENDERS;
  protected readonly genderLabel = genderLabel;
  protected readonly columns = ['select', 'avatar', 'displayName', 'username', 'email', 'phone', 'gender', 'role',
    'emailVerified', 'phoneVerified', 'status', 'registeredAt', 'lastLoginAt', 'actions'];

  protected readonly users = signal<AdminUser[]>([]);
  protected readonly total = signal(0);
  protected readonly summary = signal<UserSummary | null>(null);
  protected readonly roles = signal<Role[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly showFilters = signal(false);
  protected readonly page = signal(0);
  protected readonly pageSize = signal(20);
  protected readonly sort = signal<Sort>({ active: 'registeredAt', direction: 'desc' });
  protected readonly selection = new SelectionModel<string>(true, []);
  protected readonly selectedCount = signal(0);
  protected readonly roleNames = computed(() => new Map(this.roles().map((r) => [r.id, r.name])));

  protected readonly search = new FormControl('', { nonNullable: true });
  protected readonly filters = new FormGroup({
    role: new FormControl('', { nonNullable: true }),
    status: new FormControl('', { nonNullable: true }),
    emailVerified: new FormControl('', { nonNullable: true }),
    phoneVerified: new FormControl('', { nonNullable: true }),
    gender: new FormControl('', { nonNullable: true }),
    from: new FormControl<Date | null>(null),
    to: new FormControl<Date | null>(null),
  });
  protected readonly activeFilters = signal(0);

  constructor() {
    this.search.valueChanges.pipe(debounceTime(300)).subscribe(() => this.reload(true));
    this.filters.valueChanges.pipe(debounceTime(150)).subscribe(() => {
      const v = this.filters.getRawValue();
      this.activeFilters.set(Object.values(v).filter((x) => x !== '' && x !== null).length);
      this.reload(true);
    });
    this.selection.changed.subscribe(() => this.selectedCount.set(this.selection.selected.length));
    void this.loadRoles();
    void this.loadSummary();
    void this.load();
  }

  private params(): ListParams {
    const f = this.filters.getRawValue();
    return {
      q: this.search.value.trim(), role: f.role, status: f.status, emailVerified: f.emailVerified, phoneVerified: f.phoneVerified,
      gender: f.gender, registeredFrom: isoDate(f.from), registeredTo: isoDate(f.to),
    };
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      const s = this.sort();
      const res = await this.api.list({ ...this.params(), sort: s.direction ? s.active : 'registeredAt', direction: s.direction || 'desc',
        page: this.page() + 1, page_size: this.pageSize() });
      this.users.set(res.items);
      this.total.set(res.pagination.total_items);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : 'Could not load users.');
    } finally {
      this.loading.set(false);
    }
  }

  private async loadSummary(): Promise<void> {
    this.summary.set(await this.api.summary().catch(() => null));
  }

  private async loadRoles(): Promise<void> {
    if (!this.auth.can('roles.view')) return;
    this.roles.set((await this.api.roles().catch(() => ({ items: [] as Role[] }))).items);
  }

  protected reload(resetPage = false): void {
    if (resetPage) this.page.set(0);
    this.selection.clear();
    void this.load();
  }

  protected onSort(s: Sort): void {
    this.sort.set(s);
    this.reload(true);
  }

  protected onPage(e: PageEvent): void {
    this.page.set(e.pageIndex);
    this.pageSize.set(e.pageSize);
    this.reload();
  }

  protected clearFilters(): void {
    this.filters.reset({ role: '', status: '', emailVerified: '', phoneVerified: '', gender: '', from: null, to: null });
  }

  protected allSelected(): boolean {
    const ids = this.users().map((u) => u.id);
    return ids.length > 0 && ids.every((id) => this.selection.isSelected(id));
  }

  protected toggleAll(): void {
    if (this.allSelected()) this.selection.clear();
    else this.selection.select(...this.users().map((u) => u.id));
  }

  protected roleName(id: string): string {
    return this.roleNames().get(id) ?? id.replace(/_/g, ' ');
  }

  // ---- actions --------------------------------------------------------------------------
  async openForm(user?: AdminUser): Promise<void> {
    const ref = this.dialog.open(UserFormDialog, { data: { user, roles: this.roles() }, width: '640px', maxWidth: 'calc(100vw - 24px)' });
    const saved = await firstValueFrom(ref.afterClosed());
    if (saved) {
      this.notify.success(user ? 'User updated.' : 'User created.');
      this.reload();
      void this.loadSummary();
    }
  }

  async toggleStatus(user: AdminUser): Promise<void> {
    const deactivate = user.status === 'active';
    const ok = await this.confirm.ask({
      title: deactivate ? 'Deactivate user?' : 'Activate user?',
      message: deactivate ? `${user.displayName || user.email} will be signed out and can't sign in until reactivated.` : `${user.displayName || user.email} will be able to sign in again.`,
      confirmLabel: deactivate ? 'Deactivate' : 'Activate', danger: deactivate,
    });
    if (!ok.confirmed) return;
    await this.run(() => this.api.setStatus(user.id, deactivate ? 'inactive' : 'active'), deactivate ? 'User deactivated.' : 'User activated.');
  }

  async changeRole(user: AdminUser): Promise<void> {
    const ref = this.dialog.open(RolePickerDialog, { data: { roles: this.roles(), current: user.role, subject: user.displayName || user.email }, width: '420px' });
    const role = (await firstValueFrom(ref.afterClosed())) as string | undefined;
    if (!role || role === user.role) return;
    await this.run(() => this.api.assignRole(user.id, role), 'Role updated.');
  }

  async sendNotification(user: AdminUser): Promise<void> {
    const ref = this.dialog.open(NotifyUserDialog, { data: { name: user.displayName || user.email }, width: '460px' });
    const v = (await firstValueFrom(ref.afterClosed())) as { title: string; body: string } | undefined;
    if (!v) return;
    await this.run(() => this.api.notify(user.id, v.title, v.body), 'Notification sent.', false);
  }

  async remove(user: AdminUser): Promise<void> {
    const ok = await this.confirm.ask({
      title: 'Delete user?',
      message: `This permanently deletes ${user.email}'s sign-in account and clears their personal details. This can't be undone.`,
      confirmLabel: 'Delete', danger: true, typeToConfirm: 'DELETE',
    });
    if (!ok.confirmed) return;
    await this.run(() => this.api.remove(user.id), 'User deleted.');
  }

  async bulk(action: 'activate' | 'deactivate' | 'assign_role' | 'delete'): Promise<void> {
    const ids = [...this.selection.selected];
    let role = '';
    if (action === 'assign_role') {
      const ref = this.dialog.open(RolePickerDialog, { data: { roles: this.roles(), subject: `${ids.length} selected users` }, width: '420px' });
      role = ((await firstValueFrom(ref.afterClosed())) as string | undefined) ?? '';
      if (!role) return;
    } else {
      const ok = await this.confirm.ask({
        title: `${action === 'delete' ? 'Delete' : action === 'activate' ? 'Activate' : 'Deactivate'} ${ids.length} users?`,
        message: action === 'delete' ? 'Their sign-in accounts are deleted and personal details cleared. This can\'t be undone.' : 'You can change this again later.',
        confirmLabel: 'Continue', danger: action !== 'activate', typeToConfirm: action === 'delete' ? 'DELETE' : undefined,
      });
      if (!ok.confirmed) return;
    }
    this.busy.set(true);
    try {
      const res = await this.api.bulk(action, ids, role);
      if (res.failed.length) this.notify.error(new Error(`${res.done.length} done, ${res.failed.length} skipped: ${res.failed[0]!.message}`));
      else this.notify.success(`${res.done.length} users updated.`);
      this.reload();
      void this.loadSummary();
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }

  async exportCsv(): Promise<void> {
    this.busy.set(true);
    try {
      saveBlob(await this.api.exportCsv(this.params()), `users-${isoDate(new Date())}.csv`);
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }

  async sync(): Promise<void> {
    this.busy.set(true);
    try {
      let token: string | null | undefined;
      let processed = 0;
      let created = 0;
      do {
        const r = await this.api.sync(token ?? undefined);
        processed += r.processed;
        created += r.created;
        token = r.nextPageToken;
      } while (token);
      this.notify.success(`Synced ${processed} Firebase accounts (${created} new).`);
      this.reload();
      void this.loadSummary();
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }

  protected view(user: AdminUser): void {
    void this.router.navigate(['/users', user.id]);
  }

  private async run(fn: () => Promise<unknown>, message: string, refresh = true): Promise<void> {
    this.busy.set(true);
    try {
      await fn();
      this.notify.success(message);
      if (refresh) {
        this.reload();
        void this.loadSummary();
      }
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }
}
