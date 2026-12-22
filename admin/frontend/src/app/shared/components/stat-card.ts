import { Component, input } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { MatIcon } from '@angular/material/icon';

/** Summary metric. `value` null means "not available" (never shown as zero). */
@Component({
  selector: 'adm-stat-card',
  imports: [DecimalPipe, MatIcon],
  template: `
    <div class="adm-card stat" [class.is-loading]="loading()">
      <span class="stat__icon" [style.--tone]="'var(--adm-' + tone() + ')'"><mat-icon>{{ icon() }}</mat-icon></span>
      <div class="stat__body">
        <span class="stat__label">{{ label() }}</span>
        @if (loading()) {
          <span class="stat__skeleton" aria-hidden="true"></span>
        } @else if (value() === null || value() === undefined) {
          <span class="stat__value stat__value--na" [title]="unavailable()">—</span>
          @if (showHint()) { <span class="stat__hint">{{ unavailable() }}</span> }
        } @else {
          <span class="stat__value">{{ value() | number }}{{ suffix() }}</span>
          @if (showHint() && hint()) { <span class="stat__hint">{{ hint() }}</span> }
        }
      </div>
    </div>
  `,
  styles: `
    /* Block host + full-height card: every card in a grid row stretches to the same height. */
    :host { display: block; min-width: 0; }
    .stat { display: flex; gap: 14px; align-items: center; padding: 18px; min-height: 96px; height: 100%; }
    .stat__icon { display: grid; place-items: center; width: 46px; height: 46px; flex: none; border-radius: 14px;
      color: var(--tone); background: color-mix(in srgb, var(--tone) 14%, var(--adm-surface)); }
    .stat__body { display: grid; gap: 2px; min-width: 0; }
    .stat__label { color: var(--adm-text-muted); font-size: 13px; font-weight: 550; }
    .stat__value { font-size: 24px; font-weight: 750; letter-spacing: -0.02em; }
    .stat__value--na { color: var(--adm-text-muted); }
    .stat__hint { font-size: 12px; color: var(--adm-text-muted); }
    /* Narrow cards (phones, 6-across grids): smaller icon and padding so the label and value keep room. */
    :host { container-type: inline-size; }
    @container (max-width: 190px) {
      .stat { gap: 10px; padding: 14px 12px; min-height: 84px; }
      .stat__icon { width: 34px; height: 34px; border-radius: 10px; }
      .stat__icon mat-icon { font-size: 20px; width: 20px; height: 20px; }
      .stat__label { font-size: 12px; line-height: 1.3; }
      .stat__value { font-size: 20px; }
    }
    .stat__skeleton { display: block; width: 80px; height: 26px; border-radius: 6px; background: var(--adm-hover); }
  `,
})
export class StatCard {
  readonly label = input.required<string>();
  readonly value = input<number | null | undefined>(null);
  readonly icon = input('insights');
  readonly tone = input<'primary' | 'success' | 'warning' | 'error' | 'accent' | 'secondary'>('primary');
  readonly hint = input('');
  readonly suffix = input('');
  readonly loading = input(false);
  readonly unavailable = input('Not available');
  /** Show the small line under the value (hint / "not available" reason). The reason stays as a tooltip either way. */
  readonly showHint = input(true);
}
