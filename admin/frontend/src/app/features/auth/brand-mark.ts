import { Component, inject } from '@angular/core';
import { SiteService } from '../../core/services/site.service';

@Component({
  selector: 'adm-brand-mark',
  template: `
    <div class="brand">
      @if (site().branding.logoUrl) {
        <img [src]="site().branding.logoUrl" alt="" />
      } @else {
        <span class="brand__mark" aria-hidden="true">{{ site().branding.name.charAt(0) }}</span>
      }
      <span class="brand__name">{{ site().branding.name }}</span>
    </div>
  `,
  styleUrl: './auth-layout.scss',
  host: { style: 'display:block;min-height:0;padding:0' },
})
export class BrandMark {
  protected readonly site = inject(SiteService).site;
}
