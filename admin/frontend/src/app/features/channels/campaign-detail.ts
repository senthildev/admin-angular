import { Component, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatChipListbox, MatChipOption } from '@angular/material/chips';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { NotifyService } from '../../core/services/notify.service';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { Campaign, ChannelType, Delivery } from './channels.models';
import { CHANNEL_META } from './channel-fields';
import { ChannelsService } from './channels.service';

/** Side drawer: campaign summary, delivery counts and per-recipient delivery log. */
@Component({
  selector: 'adm-campaign-detail',
  imports: [DatePipe, DecimalPipe, MatButton, MatIconButton, MatIcon, MatTableModule, MatPaginator, MatChipListbox, MatChipOption, StatusChip, StateView],
  template: `
    <div class="drawer">
      <header class="head">
        <div>
          <p class="adm-muted adm-mono id">{{ data.id }}</p>
          <h2>{{ campaign()?.title || 'Campaign' }}</h2>
        </div>
        <button mat-icon-button type="button" (click)="ref.close(changed)" aria-label="Close"><mat-icon>close</mat-icon></button>
      </header>
      @if (error()) {
        <adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" />
      } @else if (campaign(); as c) {
        <div class="meta">
          <adm-status-chip [status]="c.status" />
          @for (ch of c.channels; track ch) { <span class="tag"><mat-icon>{{ icon(ch) }}</mat-icon>{{ label(ch) }}</span> }
        </div>
        <dl class="facts">
          <div><dt>Created</dt><dd>{{ c.createdAt | date: 'd MMM yyyy, h:mm a' }} · {{ c.createdByEmail }}</dd></div>
          @if (c.scheduledAt) { <div><dt>Scheduled</dt><dd>{{ c.scheduledAt | date: 'd MMM yyyy, h:mm a' }}</dd></div> }
          @if (c.completedAt) { <div><dt>Completed</dt><dd>{{ c.completedAt | date: 'd MMM yyyy, h:mm a' }}</dd></div> }
          <div><dt>Estimated cost</dt><dd>{{ c.estimatedCost | number: '1.2-2' }}</dd></div>
        </dl>
        <div class="counts">
          <div><span>{{ c.recipientCount | number }}</span>Recipients</div>
          <div><span>{{ c.counts.sent | number }}</span>Sent</div>
          <div class="ok"><span>{{ c.counts.delivered | number }}</span>Delivered</div>
          <div class="bad"><span>{{ c.counts.failed | number }}</span>Failed</div>
        </div>
        @if ((c.status === 'scheduled' || c.status === 'queued') && auth.can('channel.create')) {
          <button mat-stroked-button type="button" class="cancel" (click)="cancel(c)"><mat-icon>cancel_schedule_send</mat-icon> Cancel campaign</button>
        }
        <h3>Deliveries</h3>
        <mat-chip-listbox [value]="status()" (change)="setStatus($event.value ?? '')" aria-label="Filter deliveries">
          <mat-chip-option value="">All</mat-chip-option>
          @for (s of statuses; track s) { <mat-chip-option [value]="s">{{ s }}</mat-chip-option> }
        </mat-chip-listbox>
        @if (!deliveries().length) {
          <adm-state icon="outbox" title="No deliveries" [message]="c.status === 'scheduled' ? 'Deliveries are created when the campaign starts.' : 'Nothing matches this filter.'" />
        } @else {
          <div class="adm-table-wrap">
            <table mat-table [dataSource]="deliveries()">
              <ng-container matColumnDef="to"><th mat-header-cell *matHeaderCellDef>Recipient</th><td mat-cell *matCellDef="let d"><span class="adm-mono">{{ d.to }}</span></td></ng-container>
              <ng-container matColumnDef="channel"><th mat-header-cell *matHeaderCellDef>Channel</th><td mat-cell *matCellDef="let d">{{ label(d.channel) }}</td></ng-container>
              <ng-container matColumnDef="status"><th mat-header-cell *matHeaderCellDef>Status</th><td mat-cell *matCellDef="let d"><adm-status-chip [status]="d.status" /></td></ng-container>
              <ng-container matColumnDef="detail"><th mat-header-cell *matHeaderCellDef>Detail</th>
                <td mat-cell *matCellDef="let d"><span class="detail">{{ d.error || (d.attempts > 1 ? d.attempts + ' attempts' : '') }}</span></td></ng-container>
              <tr mat-header-row *matHeaderRowDef="cols"></tr>
              <tr mat-row *matRowDef="let row; columns: cols"></tr>
            </table>
          </div>
          <mat-paginator [length]="total()" [pageSize]="pageSize" [pageIndex]="page() - 1" [pageSizeOptions]="[20, 50, 100]" (page)="onPage($event)" />
        }
      } @else {
        <adm-state kind="loading" />
      }
    </div>
  `,
  styles: `
    .drawer { display: grid; gap: 14px; padding: 20px; align-content: start; }
    .head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; h2 { margin: 0; font-size: 19px; } }
    .id { margin: 0; font-size: 11.5px; }
    .meta { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .tag { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: 999px; background: var(--adm-neutral-soft); font-size: 12px; font-weight: 600;
      mat-icon { font-size: 16px; width: 16px; height: 16px; } }
    .facts { display: grid; gap: 6px; margin: 0; div { display: grid; grid-template-columns: 120px 1fr; gap: 8px; font-size: 13px; } dt { color: var(--adm-text-muted); } dd { margin: 0; } }
    .counts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px;
      div { display: grid; padding: 10px; border-radius: var(--adm-radius); background: var(--adm-neutral-soft); font-size: 12px; color: var(--adm-text-muted); }
      span { font-size: 20px; font-weight: 700; color: var(--adm-text); }
      .ok { background: var(--adm-success-soft); } .bad { background: var(--adm-error-soft); } }
    .cancel { justify-self: start; }
    h3 { margin: 6px 0 0; font-size: 15px; }
    .detail { font-size: 12.5px; color: var(--adm-text-muted); }
  `,
})
export class CampaignDetail {
  protected readonly data = inject<{ id: string }>(MAT_DIALOG_DATA);
  protected readonly ref = inject(MatDialogRef<CampaignDetail>);
  private readonly svc = inject(ChannelsService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  protected readonly auth = inject(AuthService);
  protected readonly meta = CHANNEL_META;
  protected label(c: string): string {
    return CHANNEL_META[c as ChannelType]?.label ?? c;
  }
  protected icon(c: string): string {
    return CHANNEL_META[c as ChannelType]?.icon ?? 'forum';
  }
  protected readonly statuses = ['queued', 'sent', 'delivered', 'failed'];
  protected readonly cols = ['to', 'channel', 'status', 'detail'];
  protected readonly pageSize = 20;
  protected readonly campaign = signal<Campaign | null>(null);
  protected readonly deliveries = signal<Delivery[]>([]);
  protected readonly total = signal(0);
  protected readonly page = signal(1);
  protected readonly status = signal('');
  protected readonly error = signal('');
  protected changed = false;
  private size = 20;

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    try {
      const [c, d] = await Promise.all([
        this.svc.campaign(this.data.id),
        this.svc.deliveries(this.data.id, { page: this.page(), page_size: this.size, status: this.status() }),
      ]);
      this.campaign.set(c);
      this.deliveries.set(d.items);
      this.total.set(d.pagination.total_items);
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Could not load the campaign.');
    }
  }

  protected setStatus(s: string): void {
    this.status.set(s);
    this.page.set(1);
    void this.load();
  }

  protected onPage(e: PageEvent): void {
    this.page.set(e.pageIndex + 1);
    this.size = e.pageSize;
    void this.load();
  }

  async cancel(c: Campaign): Promise<void> {
    const r = await this.confirm.ask({ title: 'Cancel this campaign?', message: `“${c.title}” won't be sent.`, confirmLabel: 'Cancel campaign', danger: true });
    if (!r.confirmed) return;
    try {
      this.campaign.set(await this.svc.cancel(c.id));
      this.changed = true;
      this.notify.success('Campaign cancelled.');
    } catch (err) {
      this.notify.error(err);
    }
  }
}
