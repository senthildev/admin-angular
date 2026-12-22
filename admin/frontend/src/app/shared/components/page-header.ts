import { Component, input } from '@angular/core';

/** Page title, optional subtitle and an actions slot (`<ng-content select="[actions]">`). */
@Component({
  selector: 'adm-page-header',
  template: `
    <div class="head">
      <div>
        <h1>{{ title() }}</h1>
        @if (subtitle()) { <p>{{ subtitle() }}</p> }
      </div>
      <div class="actions"><ng-content select="[actions]" /></div>
    </div>
  `,
  styles: `
    .head { display: flex; flex-wrap: wrap; align-items: flex-end; justify-content: space-between; gap: 12px; }
    h1 { margin: 0; font-size: 22px; font-weight: 700; }
    p { margin: 4px 0 0; color: var(--adm-text-muted); }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  `,
})
export class PageHeader {
  readonly title = input.required<string>();
  readonly subtitle = input('');
}
