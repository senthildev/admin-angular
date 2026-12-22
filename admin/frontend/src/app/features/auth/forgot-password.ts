import { Component, inject, signal } from '@angular/core';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { BrandMark } from './brand-mark';

@Component({
  selector: 'adm-forgot-password',
  imports: [ReactiveFormsModule, RouterLink, MatButton, MatFormField, MatLabel, MatInput, MatIcon, BrandMark],
  template: `
    <section class="card adm-card" aria-labelledby="fp-title">
      <adm-brand-mark />
      <h1 id="fp-title">Reset your password</h1>
      <p class="sub">We'll email a reset link to the address on your account.</p>
      @if (done()) {
        <p class="ok" role="status">{{ done() }}</p>
      } @else {
        <form (submit)="$event.preventDefault(); submit()">
          <mat-form-field>
            <mat-label>Username or email</mat-label>
            <input matInput [formControl]="identifier" autocomplete="username" autofocus />
          </mat-form-field>
          @if (error()) { <p class="err" role="alert"><mat-icon>error</mat-icon>{{ error() }}</p> }
          <button mat-flat-button class="submit" type="submit" [disabled]="busy() || identifier.invalid">Send reset link</button>
        </form>
      }
      <p class="foot"><a routerLink="/login">Back to sign in</a></p>
    </section>
  `,
  styleUrl: './auth-layout.scss',
})
export class ForgotPasswordPage {
  private readonly auth = inject(AuthService);
  protected readonly identifier = new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.minLength(3)] });
  protected readonly busy = signal(false);
  protected readonly done = signal('');
  protected readonly error = signal('');

  async submit(): Promise<void> {
    this.busy.set(true);
    this.error.set('');
    try {
      this.done.set(await this.auth.sendPasswordReset(this.identifier.value.trim()));
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Could not send the email.');
    } finally {
      this.busy.set(false);
    }
  }
}
