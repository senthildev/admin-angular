import { Component, input, output } from '@angular/core';
import { MatIcon } from '@angular/material/icon';
import { MatButton } from '@angular/material/button';
import { MatProgressSpinner } from '@angular/material/progress-spinner';

/** Empty, error and loading placeholders for lists and panels. */
@Component({
  selector: 'adm-state',
  imports: [MatIcon, MatButton, MatProgressSpinner],
  template: `
    <div class="state" [attr.role]="kind() === 'error' ? 'alert' : 'status'">
      @if (kind() === 'loading') {
        <mat-progress-spinner mode="indeterminate" diameter="32" />
      } @else {
        <span class="state__icon" [class.is-error]="kind() === 'error'"><mat-icon>{{ icon() || (kind() === 'error' ? 'error' : 'inbox') }}</mat-icon></span>
      }
      <strong>{{ title() || (kind() === 'loading' ? 'Loading…' : kind() === 'error' ? 'Something went wrong' : 'Nothing here yet') }}</strong>
      @if (message()) { <p>{{ message() }}</p> }
      @if (actionLabel()) {
        <button mat-stroked-button type="button" (click)="action.emit()">{{ actionLabel() }}</button>
      }
    </div>
  `,
  styles: `
    .state { display: grid; justify-items: center; gap: 8px; padding: 40px 20px; text-align: center; color: var(--adm-text-muted); }
    .state__icon { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 16px; background: var(--adm-neutral-soft); color: var(--adm-text-muted); }
    .state__icon.is-error { background: var(--adm-error-soft); color: var(--adm-error); }
    strong { color: var(--adm-text); font-size: 15px; }
    p { margin: 0; max-width: 460px; }
  `,
})
export class StateView {
  readonly kind = input<'empty' | 'error' | 'loading'>('empty');
  readonly title = input('');
  readonly message = input('');
  readonly icon = input('');
  readonly actionLabel = input('');
  readonly action = output<void>();
}
