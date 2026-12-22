import { Component, effect, inject, input, signal } from '@angular/core';
import { DatePipe, TitleCasePipe } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatTabsModule } from '@angular/material/tabs';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ApiError } from '../../core/models/api.models';
import { Role, UserDetail, UsersApi, genderLabel } from './users-api';
import { NotifyUserDialog, RolePickerDialog, UserFormDialog } from './user-dialogs';
import { UserAvatar } from './user-avatar';

@Component({
  selector: 'adm-user-detail',
  imports: [DatePipe, TitleCasePipe, RouterLink, MatButton, MatIcon, MatTabsModule, PageHeader, StatusChip, StateView, UserAvatar],
  templateUrl: './user-detail.html',
  styleUrl: './user-detail.scss',
})
export class UserDetailPage {
  /** Route param (component input binding). */
  readonly id = input.required<string>();
  private readonly api = inject(UsersApi);
  private readonly dialog = inject(MatDialog);
  private readonly confirm = inject(ConfirmService);
  private readonly notify = inject(NotifyService);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);
  protected readonly genderLabel = genderLabel;

  protected readonly user = signal<UserDetail | null>(null);
  protected readonly roles = signal<Role[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly notFound = signal(false);
  protected readonly busy = signal(false);

  constructor() {
    effect(() => void this.load(this.id()));
    if (this.auth.can('roles.view')) void this.api.roles().then((r) => this.roles.set(r.items)).catch(() => undefined);
  }

  async load(id = this.id()): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      this.user.set(await this.api.get(id));
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) this.notFound.set(true);
      else this.error.set(e instanceof Error ? e.message : 'Could not load this user.');
    } finally {
      this.loading.set(false);
    }
  }

  protected location(u: UserDetail): string {
    return [u.state, u.country].filter((x) => !!x).join(', ');
  }

  protected isSelf(): boolean {
    return this.auth.me()?.uid === this.user()?.id;
  }

  async edit(): Promise<void> {
    const ref = this.dialog.open(UserFormDialog, { data: { user: this.user()!, roles: this.roles() }, width: '640px', maxWidth: 'calc(100vw - 24px)' });
    if (await firstValueFrom(ref.afterClosed())) {
      this.notify.success('User updated.');
      void this.load();
    }
  }

  async changeRole(): Promise<void> {
    const u = this.user()!;
    const ref = this.dialog.open(RolePickerDialog, { data: { roles: this.roles(), current: u.role, subject: u.displayName || u.email }, width: '420px' });
    const role = (await firstValueFrom(ref.afterClosed())) as string | undefined;
    if (role && role !== u.role) await this.run(() => this.api.assignRole(u.id, role), 'Role updated.');
  }

  async toggleStatus(): Promise<void> {
    const u = this.user()!;
    const deactivate = u.status === 'active';
    const ok = await this.confirm.ask({
      title: deactivate ? 'Deactivate user?' : 'Activate user?',
      message: deactivate ? 'They are signed out everywhere and cannot sign in until reactivated.' : 'They will be able to sign in again.',
      confirmLabel: deactivate ? 'Deactivate' : 'Activate', danger: deactivate,
    });
    if (ok.confirmed) await this.run(() => this.api.setStatus(u.id, deactivate ? 'inactive' : 'active'), deactivate ? 'User deactivated.' : 'User activated.');
  }

  async sendNotification(): Promise<void> {
    const u = this.user()!;
    const ref = this.dialog.open(NotifyUserDialog, { data: { name: u.displayName || u.email }, width: '460px' });
    const v = (await firstValueFrom(ref.afterClosed())) as { title: string; body: string } | undefined;
    if (v) await this.run(() => this.api.notify(u.id, v.title, v.body), 'Notification sent.', false);
  }

  async remove(): Promise<void> {
    const u = this.user()!;
    const ok = await this.confirm.ask({
      title: 'Delete user?', message: `This deletes ${u.email}'s sign-in account and clears their personal details. This can't be undone.`,
      confirmLabel: 'Delete', danger: true, typeToConfirm: 'DELETE',
    });
    if (!ok.confirmed) return;
    this.busy.set(true);
    try {
      await this.api.remove(u.id);
      this.notify.success('User deleted.');
      await this.router.navigateByUrl('/users');
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }

  private async run(fn: () => Promise<unknown>, message: string, refresh = true): Promise<void> {
    this.busy.set(true);
    try {
      await fn();
      this.notify.success(message);
      if (refresh) await this.load();
    } catch (e) {
      this.notify.error(e);
    } finally {
      this.busy.set(false);
    }
  }
}
