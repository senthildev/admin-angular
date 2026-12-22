import { Component, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { AuthService } from '../../core/auth/auth.service';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { SHARED_STYLES, SessionInfo } from './security.models';

/** Recent sign-ins (device details from the browser's user agent only — no guessed locations). */
@Component({
  selector: 'adm-sessions-card',
  imports: [DatePipe, MatButton, MatIcon, StatusChip, StateView],
  template: `
    <section class="adm-card">
      <div class="adm-card__head">
        <h2>Recent login activity</h2>
        <div class="row">
          <button mat-stroked-button type="button" (click)="revokeOthers(false)" [disabled]="busy() || !others()">Sign out other sessions</button>
          <button mat-button type="button" (click)="revokeOthers(true)" [disabled]="busy()">Sign out everywhere</button>
        </div>
      </div>
      @if (error()) {
        <adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" />
      } @else if (!items()) {
        <adm-state kind="loading" />
      } @else {
        <ul class="list">
          @for (s of items(); track s.id) {
            <li [class.is-current]="s.current">
              <mat-icon class="dev">{{ s.device === 'Mobile' ? 'mobile_2' : 'computer' }}</mat-icon>
              <div class="info">
                <strong>{{ s.browser }} on {{ s.os }}</strong>
                <span class="muted small">Signed in {{ s.createdAt | date: 'd MMM y, h:mm a' }} · last active {{ s.lastSeenAt | date: 'd MMM, h:mm a' }}</span>
              </div>
              @if (s.current) {
                <adm-status-chip status="active" label="This device" tone="primary" />
              } @else {
                <adm-status-chip [status]="s.status" />
                @if (s.status === 'active') {
                  <button mat-button type="button" (click)="revoke(s)" [attr.aria-label]="'Sign out ' + s.browser + ' on ' + s.os">Sign out</button>
                }
              }
            </li>
          } @empty {
            <li class="muted">No sessions yet.</li>
          }
        </ul>
      }
    </section>
  `,
  styles: SHARED_STYLES + `
    .list { list-style: none; margin: 0; padding: 4px 20px 12px; }
    .list li { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--adm-border); }
    .list li:last-child { border-bottom: 0; }
    .dev { color: var(--adm-text-muted); }
    .is-current .dev { color: var(--adm-primary); }
    .info { display: grid; flex: 1 1 240px; min-width: 0; }
  `,
})
export class SessionsCard {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly auth = inject(AuthService);
  protected readonly items = signal<SessionInfo[] | null>(null);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly others = () => (this.items() ?? []).some((s) => !s.current && s.status === 'active');

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    try {
      this.items.set((await this.api.get<{ items: SessionInfo[] }>('/security/sessions')).items);
      this.error.set('');
    } catch {
      this.error.set('Sessions could not be loaded.');
    }
  }

  async revoke(s: SessionInfo): Promise<void> {
    try {
      await this.api.delete(`/security/sessions/${s.id}`);
      this.notify.success('Session signed out.');
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  async revokeOthers(everywhere: boolean): Promise<void> {
    const res = await this.confirm.ask({
      title: everywhere ? 'Sign out everywhere?' : 'Sign out other sessions?',
      message: everywhere ? 'Every device, including this one, will need to sign in again.' : 'Every other browser and device will be signed out.',
      confirmLabel: 'Sign out', danger: everywhere,
    });
    if (!res.confirmed) return;
    this.busy.set(true);
    try {
      const r = await this.api.post<{ revoked: number; reauthRequired: boolean }>('/security/sessions/revoke-others', { everywhere });
      if (r.reauthRequired) {
        await this.auth.logout();
        return;
      }
      this.notify.success(`Signed out ${r.revoked} session(s).`);
      await this.load();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }
}
