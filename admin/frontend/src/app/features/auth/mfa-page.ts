import { Component, inject, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { BrandMark } from './brand-mark';

@Component({
  selector: 'adm-mfa-page',
  imports: [ReactiveFormsModule, MatButton, MatFormField, MatLabel, MatHint, MatInput, MatIcon, BrandMark],
  template: `
    <section class="card adm-card" aria-labelledby="mfa-title">
      <adm-brand-mark />
      <h1 id="mfa-title">Two-step verification</h1>
      <p class="sub">Enter the 6-digit code from your authenticator app, or one of your recovery codes.</p>
      <form (submit)="$event.preventDefault(); submit()">
        <mat-form-field>
          <mat-label>Code</mat-label>
          <input matInput [formControl]="code" autocomplete="one-time-code" inputmode="text" autofocus />
          <mat-hint>Recovery codes look like ABCD-EFGH-IJKL.</mat-hint>
        </mat-form-field>
        @if (error()) { <p class="err" role="alert"><mat-icon>error</mat-icon>{{ error() }}</p> }
        <button mat-flat-button class="submit" type="submit" [disabled]="busy()">Verify</button>
        <button mat-button type="button" (click)="auth.logout()">Use a different account</button>
      </form>
    </section>
  `,
  styleUrl: './auth-layout.scss',
})
export class MfaPage {
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  protected readonly code = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.minLength(6)] });
  protected readonly busy = signal(false);
  protected readonly error = signal('');

  async submit(): Promise<void> {
    if (this.code.invalid) return;
    this.busy.set(true);
    this.error.set('');
    try {
      await this.auth.verifyMfa(this.code.value.trim());
      await this.router.navigateByUrl(this.route.snapshot.queryParamMap.get('next') || '/dashboard');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Verification failed.');
    } finally {
      this.busy.set(false);
    }
  }
}
