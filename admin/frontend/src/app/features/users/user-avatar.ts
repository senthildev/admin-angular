import { Component, computed, input } from '@angular/core';

/** Photo or initials avatar for user lists. */
@Component({
  selector: 'adm-user-avatar',
  template: `
    @if (photo()) {
      <img [src]="photo()" alt="" [width]="size()" [height]="size()" loading="lazy" referrerpolicy="no-referrer" />
    } @else {
      <span aria-hidden="true">{{ initials() }}</span>
    }
  `,
  host: { '[style.--s]': 'size() + "px"' },
  styles: `
    :host { display: inline-grid; place-items: center; flex: none; width: var(--s); height: var(--s); border-radius: 50%; overflow: hidden;
      background: var(--adm-primary-soft); color: var(--adm-primary-strong); font-weight: 700; font-size: calc(var(--s) * 0.38); }
    img { width: 100%; height: 100%; object-fit: cover; }
  `,
})
export class UserAvatar {
  readonly name = input('');
  readonly photo = input('');
  readonly size = input(36);
  protected readonly initials = computed(() =>
    (this.name() || '?').split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join('') || '?');
}
