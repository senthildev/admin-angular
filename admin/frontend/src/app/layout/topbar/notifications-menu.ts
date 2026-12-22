import { Component, DestroyRef, afterNextRender, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { DatePipe } from '@angular/common';
import { MatBadge } from '@angular/material/badge';
import { MatIcon } from '@angular/material/icon';
import { MatIconButton, MatButton } from '@angular/material/button';
import { MatMenu, MatMenuTrigger } from '@angular/material/menu';
import { MatTooltip } from '@angular/material/tooltip';
import { ApiService } from '../../core/services/api.service';
import { PageResult } from '../../core/models/api.models';

export interface AppNotification {
  id: string;
  title: string;
  body: string;
  type: string;
  route: string;
  read: boolean;
  createdAt: string;
}

/** Topbar notification centre. Only notifications the user may see are returned by the API. */
@Component({
  selector: 'adm-notifications-menu',
  imports: [DatePipe, MatBadge, MatIcon, MatIconButton, MatButton, MatMenu, MatMenuTrigger, MatTooltip],
  template: `
    <button mat-icon-button [matMenuTriggerFor]="menu" (menuOpened)="load()" aria-label="Notifications" matTooltip="Notifications"
      [matBadge]="unread() || null" matBadgeSize="small" matBadgeColor="warn" [matBadgeHidden]="!unread()">
      <mat-icon>notifications</mat-icon>
    </button>
    <mat-menu #menu="matMenu" xPosition="before" class="adm-notifications">
      <div class="head" (click)="$event.stopPropagation()">
        <strong>Notifications</strong>
        <button mat-button type="button" [disabled]="!unread()" (click)="readAll()">Mark all as read</button>
      </div>
      @if (error()) {
        <p class="state">{{ error() }}</p>
      } @else if (!items().length) {
        <p class="state">You're all caught up.</p>
      }
      @for (n of items(); track n.id) {
        <button type="button" class="item" [class.is-unread]="!n.read" (click)="open(n)">
          <mat-icon class="item__icon">{{ icon(n.type) }}</mat-icon>
          <span class="item__text">
            <span class="item__title">{{ n.title }}</span>
            <span class="item__body">{{ n.body }}</span>
            <span class="item__time">{{ n.createdAt | date: 'd MMM, h:mm a' }}</span>
          </span>
        </button>
      }
    </mat-menu>
  `,
  styles: `
    ::ng-deep .adm-notifications { width: 360px; max-width: calc(100vw - 32px) !important; }
    .head { display: flex; align-items: center; justify-content: space-between; padding: 4px 8px 8px 16px; border-bottom: 1px solid var(--adm-border); }
    .state { padding: 16px; color: var(--adm-text-muted); margin: 0; }
    .item { display: flex; gap: 12px; width: 100%; padding: 10px 16px; border: 0; background: none; text-align: left; cursor: pointer; color: var(--adm-text); font: inherit; }
    .item:hover { background: var(--adm-hover); }
    .item.is-unread { background: var(--adm-primary-soft); }
    .item__icon { color: var(--adm-primary); flex: none; }
    .item__text { display: grid; gap: 2px; min-width: 0; }
    .item__title { font-weight: 600; }
    .item__body { font-size: 12.5px; color: var(--adm-text-muted); overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
    .item__time { font-size: 11px; color: var(--adm-text-muted); }
  `,
})
export class NotificationsMenu {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  protected readonly items = signal<AppNotification[]>([]);
  protected readonly unread = signal(0);
  protected readonly error = signal('');

  constructor() {
    const destroyRef = inject(DestroyRef);
    afterNextRender(() => {
      void this.refreshCount();
      const t = setInterval(() => void this.refreshCount(), 60_000);
      destroyRef.onDestroy(() => clearInterval(t));
    });
  }

  async refreshCount(): Promise<void> {
    try {
      this.unread.set((await this.api.get<{ count: number }>('/notifications/unread-count')).count);
    } catch {
      /* topbar keeps the last value */
    }
  }

  async load(): Promise<void> {
    try {
      const page = await this.api.get<PageResult<AppNotification>>('/notifications', { page: 1, page_size: 15 });
      this.items.set(page.items);
      this.error.set('');
    } catch {
      this.error.set('Notifications could not be loaded.');
    }
  }

  async open(n: AppNotification): Promise<void> {
    if (!n.read) {
      await this.api.post(`/notifications/${n.id}/read`).catch(() => undefined);
      this.items.update((list) => list.map((x) => (x.id === n.id ? { ...x, read: true } : x)));
      this.unread.update((c) => Math.max(0, c - 1));
    }
    if (n.route) void this.router.navigateByUrl(n.route);
  }

  async readAll(): Promise<void> {
    await this.api.post('/notifications/read-all').catch(() => undefined);
    this.items.update((list) => list.map((x) => ({ ...x, read: true })));
    this.unread.set(0);
  }

  protected icon(type: string): string {
    return ({ user: 'person_add', payment: 'payments', subscription: 'workspace_premium', channel: 'forum', security: 'shield', backup: 'backup', ai: 'neurology' } as Record<string, string>)[type] ?? 'notifications';
  }
}
