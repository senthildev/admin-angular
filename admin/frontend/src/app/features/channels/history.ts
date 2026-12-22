import { Component, inject, input, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { MatDialog } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ApiError } from '../../core/models/api.models';
import { CHANNEL_TYPES, Campaign, ChannelType } from './channels.models';
import { CHANNEL_META } from './channel-fields';
import { ChannelsService } from './channels.service';
import { CampaignDetail } from './campaign-detail';

/** Message history: campaigns with filters; a row opens the detail drawer. */
@Component({
  selector: 'adm-message-history',
  imports: [DatePipe, DecimalPipe, ReactiveFormsModule, MatButton, MatIcon, MatTableModule, MatPaginator, MatFormField, MatLabel, MatInput,
    MatSelect, MatOption, StatusChip, StateView],
  template: `
    <div class="adm-card">
      <div class="adm-card__head">
        <h2>Message history</h2>
        <button mat-button type="button" (click)="load()"><mat-icon>refresh</mat-icon> Refresh</button>
      </div>
      <div class="adm-filters">
        <mat-form-field>
          <mat-label>Search title</mat-label>
          <input matInput [formControl]="search" />
        </mat-form-field>
        <mat-form-field>
          <mat-label>Channel</mat-label>
          <mat-select [value]="channel()" (selectionChange)="channel.set($event.value); reload()">
            <mat-option value="">All channels</mat-option>
            @for (c of channels; track c) { <mat-option [value]="c">{{ meta[c].label }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Status</mat-label>
          <mat-select [value]="status()" (selectionChange)="status.set($event.value); reload()">
            <mat-option value="">Any status</mat-option>
            @for (s of statuses; track s) { <mat-option [value]="s">{{ s }}</mat-option> }
          </mat-select>
        </mat-form-field>
      </div>
      @if (loading() && !items().length) {
        <adm-state kind="loading" />
      } @else if (error()) {
        <adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" />
      } @else if (!items().length) {
        <adm-state icon="outgoing_mail" title="No campaigns yet" message="Campaigns you send or schedule from Compose appear here." />
      } @else {
        <div class="adm-table-wrap">
          <table mat-table [dataSource]="items()">
            <ng-container matColumnDef="id"><th mat-header-cell *matHeaderCellDef>Campaign ID</th><td mat-cell *matCellDef="let c"><span class="adm-mono id">{{ c.id.slice(0, 8) }}</span></td></ng-container>
            <ng-container matColumnDef="title"><th mat-header-cell *matHeaderCellDef>Title</th><td mat-cell *matCellDef="let c"><strong>{{ c.title }}</strong></td></ng-container>
            <ng-container matColumnDef="channels"><th mat-header-cell *matHeaderCellDef>Channel</th>
              <td mat-cell *matCellDef="let c"><span class="icons">@for (ch of c.channels; track ch) { <mat-icon [attr.aria-label]="label(ch)">{{ icon(ch) }}</mat-icon> }</span></td></ng-container>
            <ng-container matColumnDef="recipients"><th mat-header-cell *matHeaderCellDef>Recipients</th><td mat-cell *matCellDef="let c">{{ c.recipientCount | number }}</td></ng-container>
            <ng-container matColumnDef="status"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let c"><adm-status-chip [status]="c.status" /></td></ng-container>
            <ng-container matColumnDef="createdBy"><th mat-header-cell *matHeaderCellDef>Created by</th><td mat-cell *matCellDef="let c">{{ c.createdByEmail }}</td></ng-container>
            <ng-container matColumnDef="scheduled"><th mat-header-cell *matHeaderCellDef>Scheduled</th><td mat-cell *matCellDef="let c">{{ (c.scheduledAt || c.createdAt) | date: 'd MMM, h:mm a' }}</td></ng-container>
            <ng-container matColumnDef="delivered"><th mat-header-cell *matHeaderCellDef>Delivered</th><td mat-cell *matCellDef="let c">{{ c.counts.delivered + c.counts.sent | number }}</td></ng-container>
            <ng-container matColumnDef="failed"><th mat-header-cell *matHeaderCellDef>Failed</th><td mat-cell *matCellDef="let c"><span [class.bad]="c.counts.failed">{{ c.counts.failed | number }}</span></td></ng-container>
            <tr mat-header-row *matHeaderRowDef="cols"></tr>
            <tr mat-row *matRowDef="let row; columns: cols" class="row" tabindex="0" (click)="open(row.id)" (keydown.enter)="open(row.id)"></tr>
          </table>
        </div>
        <mat-paginator [length]="total()" [pageSize]="pageSize()" [pageIndex]="page() - 1" [pageSizeOptions]="[10, 20, 50]" (page)="onPage($event)" />
      }
    </div>
  `,
  styles: `
    .id { font-size: 12px; color: var(--adm-text-muted); }
    .icons { display: inline-flex; gap: 4px; mat-icon { font-size: 18px; width: 18px; height: 18px; color: var(--adm-text-muted); } }
    .row { cursor: pointer; }
    .bad { color: var(--adm-error); font-weight: 650; }
  `,
})
export class MessageHistory {
  private readonly svc = inject(ChannelsService);
  private readonly dialog = inject(MatDialog);
  readonly openId = input<string | null>(null);

  protected readonly meta = CHANNEL_META;
  protected label(c: string): string {
    return CHANNEL_META[c as ChannelType]?.label ?? c;
  }
  protected icon(c: string): string {
    return CHANNEL_META[c as ChannelType]?.icon ?? 'forum';
  }
  protected readonly channels = CHANNEL_TYPES;
  protected readonly statuses = ['queued', 'scheduled', 'sending', 'completed', 'failed', 'cancelled'];
  protected readonly cols = ['id', 'title', 'channels', 'recipients', 'status', 'createdBy', 'scheduled', 'delivered', 'failed'];
  protected readonly items = signal<Campaign[]>([]);
  protected readonly total = signal(0);
  protected readonly page = signal(1);
  protected readonly pageSize = signal(20);
  protected readonly channel = signal('');
  protected readonly status = signal('');
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly search = new FormControl('', { nonNullable: true });
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    this.search.valueChanges.subscribe(() => {
      if (this.timer) clearTimeout(this.timer);
      this.timer = setTimeout(() => this.reload(), 300);
    });
    void this.load().then(() => {
      const id = this.openId();
      if (id) this.open(id);
    });
  }

  protected reload(): void {
    this.page.set(1);
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    try {
      const r = await this.svc.history({ page: this.page(), page_size: this.pageSize(), status: this.status(), channel: this.channel(), search: this.search.value.trim() });
      this.items.set(r.items);
      this.total.set(r.pagination.total_items);
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'History could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  protected onPage(e: PageEvent): void {
    this.page.set(e.pageIndex + 1);
    this.pageSize.set(e.pageSize);
    void this.load();
  }

  open(id: string): void {
    this.dialog
      .open(CampaignDetail, { data: { id }, position: { right: '0', top: '0' }, height: '100dvh', width: '640px', maxWidth: '100vw', panelClass: 'adm-drawer-panel', autoFocus: 'dialog' })
      .afterClosed()
      .subscribe((changed) => {
        if (changed) void this.load();
      });
  }
}
