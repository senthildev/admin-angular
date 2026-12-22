import { Component, DestroyRef, inject, input, output, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatSelect, MatOption } from '@angular/material/select';
import { ApiService } from '../../core/services/api.service';
import { NotifyService } from '../../core/services/notify.service';
import { StatusChip } from '../../shared/components/status-chip';
import { SHARED_STYLES, SecurityOverview } from './security.models';

const CODES = [
  { code: '+91', label: 'India +91' }, { code: '+1', label: 'US / Canada +1' }, { code: '+44', label: 'UK +44' },
  { code: '+971', label: 'UAE +971' }, { code: '+65', label: 'Singapore +65' }, { code: '+61', label: 'Australia +61' },
  { code: '+49', label: 'Germany +49' }, { code: '+966', label: 'Saudi Arabia +966' },
];

/** Email verification status and phone number verification by one-time SMS code. */
@Component({
  selector: 'adm-contact-verification-card',
  imports: [ReactiveFormsModule, MatButton, MatFormField, MatLabel, MatHint, MatInput, MatIcon, MatSelect, MatOption, StatusChip],
  template: `
    <section class="adm-card">
      <div class="adm-card__head"><h2>Email & phone</h2></div>
      <div class="adm-card__body body">
        <div class="line">
          <mat-icon>mail</mat-icon>
          <div class="line__text"><strong>{{ overview().email }}</strong>
            <adm-status-chip [status]="overview().emailVerified ? 'verified' : 'unverified'" /></div>
          @if (!overview().emailVerified) {
            <button mat-stroked-button type="button" (click)="sendVerification()" [disabled]="busy() || !canEdit()">Send verification email</button>
          }
        </div>

        <div class="line" id="phone">
          <mat-icon>mobile_2</mat-icon>
          <div class="line__text"><strong>{{ overview().phone || 'No phone number' }}</strong>
            @if (overview().phone) { <adm-status-chip [status]="overview().phoneVerified ? 'verified' : 'unverified'" /> }</div>
        </div>

        @if (canEdit()) {
          @if (!sentTo()) {
            <form class="otp" (submit)="$event.preventDefault(); send()">
              <mat-form-field class="cc">
                <mat-label>Country</mat-label>
                <mat-select [formControl]="cc">
                  @for (c of codes; track c.code) { <mat-option [value]="c.code">{{ c.label }}</mat-option> }
                </mat-select>
              </mat-form-field>
              <mat-form-field class="num">
                <mat-label>{{ overview().phone ? 'New phone number' : 'Phone number' }}</mat-label>
                <input matInput type="tel" inputmode="tel" [formControl]="number" autocomplete="tel-national" />
                <mat-hint>We'll text you a 6-digit code.</mat-hint>
              </mat-form-field>
              <button mat-flat-button type="submit" [disabled]="busy() || number.invalid">Send code</button>
            </form>
          } @else {
            <form class="otp" (submit)="$event.preventDefault(); verify()">
              <mat-form-field class="num">
                <mat-label>6-digit code</mat-label>
                <input matInput inputmode="numeric" maxlength="6" [formControl]="code" autocomplete="one-time-code" />
                <mat-hint>Sent to {{ sentTo() }} · expires in 10 minutes</mat-hint>
              </mat-form-field>
              <button mat-flat-button type="submit" [disabled]="busy() || code.invalid">Verify</button>
              <button mat-button type="button" (click)="send()" [disabled]="busy() || cooldown() > 0">
                {{ cooldown() > 0 ? 'Resend in ' + cooldown() + 's' : 'Resend code' }}
              </button>
              <button mat-button type="button" (click)="sentTo.set('')">Change number</button>
            </form>
          }
        }
      </div>
    </section>
  `,
  styles: SHARED_STYLES + `
    .line { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--adm-border); }
    .line > mat-icon { color: var(--adm-primary); }
    .line__text { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; flex: 1 1 220px; min-width: 0; strong { overflow-wrap: anywhere; } }
    .otp { display: flex; flex-wrap: wrap; gap: 0 12px; align-items: flex-start; }
    .cc { width: 170px; } .num { flex: 1 1 220px; width: auto; }
    .otp button { margin-top: 6px; }
  `,
})
export class ContactVerificationCard {
  private readonly api = inject(ApiService);
  private readonly notify = inject(NotifyService);
  readonly overview = input.required<SecurityOverview>();
  readonly canEdit = input(true);
  readonly changed = output<void>();
  protected readonly codes = CODES;
  protected readonly cc = new FormControl('+91', { nonNullable: true });
  protected readonly number = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^[\d\s()-]{6,15}$/)] });
  protected readonly code = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.pattern(/^\d{6}$/)] });
  protected readonly busy = signal(false);
  protected readonly sentTo = signal('');
  protected readonly cooldown = signal(0);
  private timer: ReturnType<typeof setInterval> | null = null;

  constructor() {
    inject(DestroyRef).onDestroy(() => this.timer && clearInterval(this.timer));
  }

  async sendVerification(): Promise<void> {
    await this.run(async () => this.notify.success((await this.api.post<{ message: string }>('/security/email/verification')).message));
  }

  async send(): Promise<void> {
    const phone = this.sentTo() || this.cc.value + this.number.value.replace(/\D/g, '').replace(/^0+/, '');
    await this.run(async () => {
      const r = await this.api.post<{ phone: string; resendInSeconds: number }>('/security/phone/send-otp', { phone });
      this.sentTo.set(r.phone);
      this.code.reset('');
      this.startCooldown(r.resendInSeconds);
    });
  }

  async verify(): Promise<void> {
    await this.run(async () => {
      await this.api.post('/security/phone/verify-otp', { code: this.code.value });
      this.notify.success('Phone number verified.');
      this.sentTo.set('');
      this.number.reset('');
      this.changed.emit();
    });
  }

  private startCooldown(seconds: number): void {
    this.cooldown.set(seconds);
    if (this.timer) clearInterval(this.timer);
    this.timer = setInterval(() => {
      this.cooldown.update((s) => Math.max(0, s - 1));
      if (!this.cooldown() && this.timer) clearInterval(this.timer);
    }, 1000);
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
