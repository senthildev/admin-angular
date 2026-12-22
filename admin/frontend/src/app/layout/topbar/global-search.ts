import { Component, ElementRef, computed, inject, signal, viewChild } from '@angular/core';
import { Router } from '@angular/router';
import { MatIcon } from '@angular/material/icon';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { ApiService } from '../../core/services/api.service';

export interface SearchItem {
  id: string;
  title: string;
  subtitle: string;
  route: string;
}
export interface SearchGroup {
  type: string;
  label: string;
  items: SearchItem[];
}

/** Backend-powered, permission-filtered global search (users, feeds, events, transactions, plans, settings). */
@Component({
  selector: 'adm-global-search',
  imports: [MatIcon, MatProgressSpinner],
  template: `
    <div class="search" (focusout)="onBlur($event)">
      <mat-icon class="search__icon" aria-hidden="true">search</mat-icon>
      <input #input type="search" role="combobox" aria-label="Search" placeholder="Search users, feeds, payments…"
        [attr.aria-expanded]="open()" aria-controls="global-search-results" aria-autocomplete="list"
        [attr.aria-activedescendant]="activeId()" (input)="onInput(input.value)" (keydown)="onKey($event)" (focus)="focused.set(true)" />
      <kbd class="search__kbd" aria-hidden="true">/</kbd>
      @if (open()) {
        <div class="panel" id="global-search-results" role="listbox" aria-label="Search results">
          @if (loading()) {
            <p class="state"><mat-progress-spinner diameter="18" mode="indeterminate" /> Searching…</p>
          } @else if (error()) {
            <p class="state">{{ error() }}</p>
          } @else if (!flat().length) {
            <p class="state">No results for “{{ query() }}”.</p>
          } @else {
            @for (g of groups(); track g.type) {
              <p class="group">{{ g.label }}</p>
              @for (item of g.items; track item.id) {
                <button type="button" role="option" class="option" [id]="'gs-' + g.type + '-' + item.id"
                  [class.is-active]="flat()[active()] === item" [attr.aria-selected]="flat()[active()] === item"
                  (mousedown)="$event.preventDefault()" (click)="go(item)">
                  <span class="option__title">{{ item.title }}</span>
                  <span class="option__sub">{{ item.subtitle }}</span>
                </button>
              }
            }
          }
        </div>
      }
    </div>
  `,
  styles: `
    :host { display: block; width: 100%; max-width: 460px; min-width: 0; }
    .search { position: relative; display: flex; align-items: center; height: 40px; padding: 0 12px; gap: 8px;
      border-radius: 999px; background: var(--adm-glass-strong); border: 1px solid var(--adm-border); }
    .search:focus-within { border-color: var(--adm-primary); box-shadow: 0 0 0 3px var(--adm-primary-soft); }
    .search__icon { color: var(--adm-text-muted); font-size: 20px; width: 20px; height: 20px; }
    input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--adm-text); font: inherit; }
    input::-webkit-search-cancel-button { display: none; }
    @media (max-width: 599px) { .search__kbd { display: none; } .search { padding: 0 10px; } }
    .search__kbd { font-family: var(--adm-mono); font-size: 11px; padding: 1px 6px; border-radius: 6px; border: 1px solid var(--adm-border); color: var(--adm-text-muted); }
    .panel { position: absolute; top: calc(100% + 8px); left: 0; right: 0; z-index: 30; max-height: 420px; overflow-y: auto; padding: 8px;
      border-radius: var(--adm-radius-lg); background: var(--adm-surface); border: 1px solid var(--adm-border); box-shadow: var(--adm-shadow-lg); }
    .group { margin: 8px 8px 4px; font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--adm-text-muted); }
    .option { display: grid; width: 100%; padding: 8px 10px; border: 0; border-radius: var(--adm-radius-sm); background: none; text-align: left; cursor: pointer; color: var(--adm-text); font: inherit; }
    .option.is-active, .option:hover { background: var(--adm-primary-soft); }
    .option__title { font-weight: 600; }
    .option__sub { font-size: 12px; color: var(--adm-text-muted); }
    .state { display: flex; gap: 8px; align-items: center; margin: 8px; color: var(--adm-text-muted); }
  `,
  host: { '(document:keydown./)': 'focusShortcut($event)' },
})
export class GlobalSearch {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly input = viewChild.required<ElementRef<HTMLInputElement>>('input');

  protected readonly query = signal('');
  protected readonly groups = signal<SearchGroup[]>([]);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly focused = signal(false);
  protected readonly active = signal(-1);
  protected readonly flat = computed(() => this.groups().flatMap((g) => g.items));
  protected readonly open = computed(() => this.focused() && this.query().trim().length >= 2);
  protected readonly activeId = computed(() => {
    const item = this.flat()[this.active()];
    const g = this.groups().find((x) => x.items.includes(item!));
    return item && g ? `gs-${g.type}-${item.id}` : null;
  });
  private timer: ReturnType<typeof setTimeout> | null = null;
  private seq = 0;

  protected onInput(value: string): void {
    this.query.set(value);
    this.active.set(-1);
    if (this.timer) clearTimeout(this.timer);
    if (value.trim().length < 2) {
      this.groups.set([]);
      return;
    }
    this.loading.set(true);
    this.timer = setTimeout(() => void this.run(value.trim()), 250);
  }

  private async run(q: string): Promise<void> {
    const id = ++this.seq;
    try {
      const res = await this.api.get<{ groups: SearchGroup[] }>('/search', { q });
      if (id !== this.seq) return;
      this.groups.set(res.groups.filter((g) => g.items.length));
      this.error.set('');
    } catch {
      if (id === this.seq) this.error.set('Search is unavailable right now.');
    } finally {
      if (id === this.seq) this.loading.set(false);
    }
  }

  protected onKey(e: KeyboardEvent): void {
    const n = this.flat().length;
    if (e.key === 'ArrowDown' && n) {
      e.preventDefault();
      this.active.set((this.active() + 1) % n);
    } else if (e.key === 'ArrowUp' && n) {
      e.preventDefault();
      this.active.set(this.active() <= 0 ? n - 1 : this.active() - 1);
    } else if (e.key === 'Enter' && this.flat()[this.active()]) {
      e.preventDefault();
      this.go(this.flat()[this.active()]!);
    } else if (e.key === 'Escape') {
      this.focused.set(false);
      this.input().nativeElement.blur();
    }
  }

  protected go(item: SearchItem): void {
    this.focused.set(false);
    void this.router.navigateByUrl(item.route);
  }

  protected onBlur(e: FocusEvent): void {
    if (!(e.currentTarget as HTMLElement).contains(e.relatedTarget as Node)) this.focused.set(false);
  }

  protected focusShortcut(e: Event): void {
    const t = e.target as HTMLElement;
    if (t.closest('input, textarea, [contenteditable]')) return;
    e.preventDefault();
    this.input().nativeElement.focus();
  }
}
