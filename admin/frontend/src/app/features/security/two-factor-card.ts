import { Component, inject, input, output, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { ReauthDialog, ReauthOptions } from './reauth-dialog';
import { StatusChip } from '../../shared/components/status-chip';
import { SHARED_STYLES, SecurityOverview } from './security.models';

/** Optional TOTP two-factor authentication: setup with QR code, recovery codes, disable. */
@Component({
  selector: 'adm-two-factor-card',
  imports: [ReactiveFormsModule, DatePipe, MatButton, MatFormField, MatLabel, MatHint, MatInput, MatIcon, StatusChip],
  template: `
    <section class="adm-card">
      <div class="adm-card__head">
        <h2>Two-factor authentication</h2>
        <adm-status-chip [status]="overview().twoFactorEnabled ? 'enabled' : 'disabled'" [label]="overview().twoFactorEnabled ? 'On' : 'Off'" />
      </div>
      <div class="adm-card__body body">
        @if (codes().length) {
          <div class="codes" role="region" aria-label="Recovery codes">
            <p><strong>Save these recovery codes now.</strong> Each works once if you lose your phone. They won't be shown again.</p>
            <ol>@for (c of codes(); track c) { <li class="adm-mono">{{ c }}</li> }</ol>
            <div class="row">
              <button mat-stroked-button type="button" (click)="copy()"><mat-icon>content_copy</mat-icon> Copy</button>
              <button mat-stroked-button type="button" (click)="download()"><mat-icon>download</mat-icon> Download</button>
              <span class="adm-spacer"></span>
              <button mat-flat-button type="button" (click)="codes.set([])">I've saved them</button>
            </div>
          </div>
        } @else if (setup()) {
          <p class="muted">Scan this QR code with an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…), then enter the 6-digit code it shows.</p>
          <div class="setup">
            <img [src]="setup()!.qr" width="180" height="180" alt="QR code for your authenticator app" />
            <div class="setup__side">
              <p class="muted small">Can't scan? Enter this key:</p>
              <code class="key">{{ setup()!.secret }}</code>
              <form (submit)="$event.preventDefault(); enable()">
                <mat-form-field>
                  <mat-label>6-digit code</mat-label>
                  <input matInput inputmode="numeric" maxlength="6" [formControl]="code" autocomplete="one-time-code" />
                  <mat-hint>Two-factor stays off until this code is verified.</mat-hint>
                </mat-form-field>
                <div class="row">
                  <button mat-button type="button" (click)="setup.set(null)">Cancel</button>
                  <button mat-flat-button type="submit" [disabled]="busy() || code.invalid">Verify and turn on</button>
                </div>
              </form>
            </div>
          </div>
        } @else if (overview().twoFactorEnabled) {
          <p class="muted">Turned on {{ overview().twoFactorEnabledAt | date: 'd MMM y' }}. Sign-in asks for a code from your authenticator app.
            {{ overview().recoveryCodesRemaining }} recovery code(s) left.</p>
          @if (canEdit()) {
            <div class="row">
              <button mat-stroked-button type="button" (click)="regenerate()" [disabled]="busy()"><mat-icon>refresh</mat-icon> New recovery codes</button>
              <button mat-stroked-button type="button" class="danger" (click)="disable()" [disabled]="busy()">Turn off</button>
            </div>
          }
        } @else {
          <p class="muted">Add a second step to sign-in with a code from an authenticator app. Recommended for every administrator.</p>
          @if (canEdit()) {
            <div class="row"><button mat-flat-button type="button" (click)="start()" [disabled]="busy()"><mat-icon>shield_lock</mat-icon> Set up two-factor</button></div>
          }
        }
      </div>
    </section>
  `,
  styles: SHARED_STYLES + `
    .setup { display: flex; flex-wrap: wrap; gap: 20px; align-items: flex-start; }
    .setup img { border-radius: 12px; background: #fff; padding: 8px; border: 1px solid var(--adm-border); }
    .setup__side { flex: 1 1 260px; display: grid; gap: 8px; }
    .key { display: block; padding: 8px 10px; border-radius: 8px; background: var(--adm-neutral-soft); font-family: var(--adm-mono); letter-spacing: 0.08em; overflow-wrap: anywhere; }
    .codes { padding: 16px; border-radius: var(--adm-radius); background: var(--adm-warning-soft); display: grid; gap: 8px; }
    .codes p { margin: 0; }
    .codes ol { margin: 0; padding-left: 20px; columns: 2; font-size: 14px; }
    .danger { color: var(--adm-error) !important; }
  `,
})
export class TwoFactorCard {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly dialog = inject(MatDialog);
  readonly overview = input.required<SecurityOverview>();
  readonly canEdit = input(true);
  readonly changed = output<void>();
  protected readonly busy = signal(false);
  protected readonly setup = signal<{ qr: string; secret: string } | null>(null);
  protected readonly codes = signal<string[]>([]);
  protected readonly code = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^\d{6}$/)] });

  async start(): Promise<void> {
    await this.run(async () => {
      const r = await this.api.post<{ otpauthUri: string; secret: string }>('/security/2fa/setup');
      const QR = await import('qrcode');
      const qr = await QR.toDataURL(r.otpauthUri, { margin: 1, width: 360 });
      this.code.reset('');
      this.setup.set({ qr, secret: r.secret.replace(/(.{4})/g, '$1 ').trim() });
    });
  }

  async enable(): Promise<void> {
    await this.run(async () => {
      const r = await this.api.post<{ recoveryCodes: string[] }>('/security/2fa/enable', { code: this.code.value });
      this.setup.set(null);
      this.codes.set(r.recoveryCodes);
      this.notify.success('Two-factor authentication is on.');
      this.changed.emit();
    });
  }

  private async reauth(options: ReauthOptions): Promise<{ password: string; code: string } | undefined> {
    const ref = this.dialog.open(ReauthDialog, { data: options, width: '440px', maxWidth: 'calc(100vw - 32px)' });
    return (await firstValueFrom(ref.afterClosed())) as { password: string; code: string } | undefined;
  }

  async disable(): Promise<void> {
    const res = await this.reauth({ title: 'Turn off two-factor authentication?', message: 'Sign-in will only need your password.', confirmLabel: 'Turn off', danger: true, needCode: true });
    if (!res) return;
    await this.run(async () => {
      await this.api.post('/security/2fa/disable', { password: res.password, code: res.code.trim() });
      this.notify.success('Two-factor authentication is off.');
      this.changed.emit();
    });
  }

  async regenerate(): Promise<void> {
    const res = await this.reauth({ title: 'Create new recovery codes?', message: 'Your current recovery codes stop working.', confirmLabel: 'Create codes' });
    if (!res) return;
    await this.run(async () => {
      this.codes.set((await this.api.post<{ recoveryCodes: string[] }>('/security/2fa/recovery-codes', { password: res.password })).recoveryCodes);
      this.changed.emit();
    });
  }

  protected async copy(): Promise<void> {
    await navigator.clipboard.writeText(this.codes().join('\n'));
    this.notify.info('Copied.');
  }

  protected download(): void {
    const url = URL.createObjectURL(new Blob([this.codes().join('\n') + '\n'], { type: 'text/plain' }));
    const a = Object.assign(document.createElement('a'), { href: url, download: 'recovery-codes.txt' });
    a.click();
    URL.revokeObjectURL(url);
  }

  private async run(fn: () => Promise<void>): Promise<void> {
    this.busy.set(true);
    try {
      await fn();
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }
}
