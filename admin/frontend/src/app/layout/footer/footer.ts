import { Component, inject } from '@angular/core';
import { SiteService } from '../../core/services/site.service';

/** Branding and copyright from the saved Website Settings. */
@Component({
  selector: 'adm-footer',
  template: `
    <footer>
      <span>© {{ site().footer.copyrightYear }} {{ site().branding.name }}. {{ site().footer.copyrightText }}</span>
      @if (site().footer.links.length) {
        <nav aria-label="Footer">
          @for (l of site().footer.links; track l.url) {
            <a [href]="l.url" target="_blank" rel="noopener noreferrer">{{ l.label }}</a>
          }
        </nav>
      }
    </footer>
  `,
  styles: `
    footer { display: flex; flex-wrap: wrap; gap: 8px 20px; justify-content: space-between; padding: 16px 24px 24px; color: var(--adm-text-muted); font-size: 12.5px; }
    nav { display: flex; gap: 16px; flex-wrap: wrap; }
    a { color: var(--adm-text-muted); text-decoration: none; }
    a:hover { color: var(--adm-primary-strong); text-decoration: underline; }
  `,
})
export class Footer {
  protected readonly site = inject(SiteService).site;
}
