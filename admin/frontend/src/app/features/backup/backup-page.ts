import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatTableModule } from '@angular/material/table';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatDialog } from '@angular/material/dialog';
import { MatTooltip } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { AuthService } from '../../core/auth/auth.service';
import { PageResult } from '../../core/models/api.models';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { Backup, BackupItem, formatBytes } from './backup.models';
import { CreateBackupDialog } from './create-backup-dialog';

/** Settings → Backup Settings. */
@Component({
  selector: 'adm-backup-page',
  imports: [DatePipe, ReactiveFormsModule, MatTableModule, MatPaginator, MatButton, MatIconButton, MatIcon, MatMenu, MatMenuItem, MatMenuTrigger,
    MatFormField, MatLabel, MatHint, MatInput, MatTooltip, PageHeader, StatusChip, StateView],
  templateUrl: './backup-page.html',
  styleUrl: './backup-page.scss',
})
export class BackupPage {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly dialog = inject(MatDialog);
  private readonly auth = inject(AuthService);

  protected readonly columns = ['id', 'type', 'scope', 'createdAt', 'createdBy', 'size', 'status', 'completedAt', 'actions'];
  protected readonly bytes = formatBytes;
  protected readonly catalog = signal<BackupItem[]>([]);
  protected readonly page = signal<PageResult<Backup> | null>(null);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly canCreate = computed(() => this.auth.can('backup_settings.create'));
  protected readonly canManage = computed(() => this.auth.can('backup_settings.manage_settings'));
  protected readonly canDelete = computed(() => this.auth.can('backup_settings.delete'));
  protected readonly retention = new FormControl(10, { nonNullable: true, validators: [Validators.required, Validators.min(1), Validators.max(100)] });
  protected pageIndex = 0;
  protected pageSize = 10;
  private poll: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.poll && clearTimeout(this.poll));
    void this.init();
  }

  private async init(): Promise<void> {
    try {
      const c = await this.api.get<{ items: BackupItem[]; settings: { retentionCount: number } }>('/backups/catalog');
      this.catalog.set(c.items);
      this.retention.setValue(c.settings.retentionCount);
      if (!this.canManage()) this.retention.disable();
    } catch {
      /* the list shows its own error */
    }
    await this.load();
  }

  async load(): Promise<void> {
    try {
      const p = await this.api.get<PageResult<Backup>>('/backups', { page: this.pageIndex + 1, page_size: this.pageSize });
      this.page.set(p);
      this.error.set('');
      if (this.poll) clearTimeout(this.poll);
      if (p.items.some((b) => b.status === 'pending' || b.status === 'processing')) this.poll = setTimeout(() => void this.load(), 3000);
    } catch {
      this.error.set('Backups could not be loaded.');
    }
  }

  protected onPage(e: PageEvent): void {
    this.pageIndex = e.pageIndex;
    this.pageSize = e.pageSize;
    void this.load();
  }

  async create(): Promise<void> {
    const ref = this.dialog.open(CreateBackupDialog, { data: this.catalog(), width: '480px', maxWidth: 'calc(100vw - 32px)' });
    const res = (await firstValueFrom(ref.afterClosed())) as { scope: string; include: string[] } | undefined;
    if (!res) return;
    this.busy.set(true);
    try {
      await this.api.post('/backups', res);
      this.notify.success('Backup started. It will appear as completed in a moment.');
      this.pageIndex = 0;
      await this.load();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async saveRetention(): Promise<void> {
    if (this.retention.invalid) return;
    try {
      await this.api.put('/backups/settings', { retentionCount: this.retention.value });
      this.retention.markAsPristine();
      this.notify.success('Retention saved.');
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  async download(b: Backup): Promise<void> {
    try {
      const blob = await this.api.download(`/backups/${b.id}/download`);
      const url = URL.createObjectURL(blob);
      const a = Object.assign(document.createElement('a'), { href: url, download: `backup-${b.scope}-${b.id.slice(0, 8)}.bin` });
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      this.notify.error(err);
    }
  }

  async restore(b: Backup): Promise<void> {
    const labels = b.include.map((id) => this.catalog().find((c) => c.id === id)?.label ?? id).join(', ');
    const res = await this.confirm.ask({
      title: 'Restore this backup?',
      message: `Backup from ${new Date(b.createdAt).toLocaleString()} (${b.scope}).\nRestores: ${labels}.\n\nCurrent values for these items will be replaced. A safety backup of the current state is taken first. Secrets aren't touched.`,
      confirmLabel: 'Restore', danger: true, typeToConfirm: 'RESTORE', requirePassword: true,
    });
    if (!res.confirmed) return;
    this.busy.set(true);
    try {
      await this.api.post(`/backups/${b.id}/restore`, { password: res.password, confirm: 'RESTORE' });
      this.notify.success('Backup restored. Reload to see restored branding and theme.');
      await this.load();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async remove(b: Backup): Promise<void> {
    const res = await this.confirm.ask({ title: 'Delete this backup?', message: 'The encrypted file and its record are removed permanently.', confirmLabel: 'Delete', danger: true });
    if (!res.confirmed) return;
    try {
      await this.api.delete(`/backups/${b.id}`);
      this.notify.success('Backup deleted.');
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected typeLabel(t: string): string {
    return ({ manual: 'Manual', pre_restore: 'Safety (pre-restore)', scheduled: 'Scheduled' } as Record<string, string>)[t] ?? t;
  }
}
