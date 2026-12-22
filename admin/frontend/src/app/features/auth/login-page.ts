import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatError, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { AuthService } from '../../core/auth/auth.service';
import { SiteService } from '../../core/services/site.service';
import { ApiError } from '../../core/models/api.models';
import { BrandMark } from './brand-mark';

/** Admin sign-in (no sign-up: accounts are created by an administrator). */
@Component({
  selector: 'adm-login-page',
  imports: [ReactiveFormsModule, RouterLink, MatButton, MatIconButton, MatFormField, MatLabel, MatError, MatSuffix, MatInput, MatIcon, MatProgressSpinner, BrandMark],
  template: `
    <section class="card adm-card" aria-labelledby="login-title">
      <adm-brand-mark />
      <h1 id="login-title">Sign in</h1>
      <p class="sub">Welcome back to {{ site().branding.name }}.</p>
      <form [formGroup]="form" (ngSubmit)="submit()">
        <mat-form-field>
          <mat-label>Username or email</mat-label>
          <input matInput formControlName="identifier" autocomplete="username" autofocus />
          <mat-error>Enter your username or email.</mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Password</mat-label>
          <input matInput [type]="show() ? 'text' : 'password'" formControlName="password" autocomplete="current-password" />
          <button mat-icon-button matSuffix type="button" (click)="show.set(!show())" [attr.aria-label]="show() ? 'Hide password' : 'Show password'">
            <mat-icon>{{ show() ? 'visibility_off' : 'visibility' }}</mat-icon>
          </button>
          <mat-error>Enter your password.</mat-error>
        </mat-form-field>
        <div class="row"><span></span><a routerLink="/forgot-password">Forgot password?</a></div>
        @if (error()) {
          <p class="err" role="alert"><mat-icon>error</mat-icon>{{ error() }}</p>
        }
        <button mat-flat-button class="submit" type="submit" [disabled]="busy()">
          @if (busy()) { <mat-progress-spinner mode="indeterminate" diameter="18" /> Signing in… } @else { Sign in }
        </button>
      </form>
      <p class="foot">© {{ site().footer.copyrightYear }} {{ site().branding.name }}</p>
    </section>
  `,
  styleUrl: './auth-layout.scss',
})
export class LoginPage {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  protected readonly site = inject(SiteService).site;
  protected readonly busy = signal(false);
  protected readonly error = signal('');
  protected readonly show = signal(false);
  protected readonly form = new FormGroup({
    identifier: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.minLength(3)] }),
    password: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
  });

  async submit(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.busy.set(true);
    this.error.set('');
    try {
      const { identifier, password } = this.form.getRawValue();
      const { mfaRequired } = await this.auth.login(identifier, password);
      const next = this.route.snapshot.queryParamMap.get('next') || '/dashboard';
      await this.router.navigateByUrl(mfaRequired ? `/login/verify?next=${encodeURIComponent(next)}` : next);
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Sign-in failed. Please try again.');
    } finally {
      this.busy.set(false);
    }
  }
}
