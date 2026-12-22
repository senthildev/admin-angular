import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatFormField, MatLabel, MatPrefix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatIcon } from '@angular/material/icon';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatSort, MatSortHeader, Sort } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatProgressBar } from '@angular/material/progress-bar';
import { debounceTime } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { StatusChip } from '../../shared/components/status-chip';
import { FeedsApi } from './feeds-api.service';
import { BulkAction, FEED_STATUSES, FEED_TYPES, Feed, typeLabel } from './feeds.models';

@Component({
  selector: 'adm-feeds-page',
  imports: [
    DatePipe, ReactiveFormsModule, RouterLink, MatButton, MatIconButton, MatCheckbox, MatFormField, MatLabel, MatPrefix, MatInput,
    MatSelect, MatOption, MatIcon, MatMenu, MatMenuItem, MatMenuTrigger, MatPaginator, MatSort, MatSortHeader, MatTableModule,
    MatDatepickerModule, MatProgressBar, PageHeader, StateView, StatusChip,
  ],
  providers: [provideNativeDateAdapter()],
  templateUrl: './feeds-page.html',
  styleUrl: './feeds-page.scss',
})
export class FeedsPage {
  private readonly api = inject(FeedsApi);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);

  protected readonly types = FEED_TYPES;
  protected readonly statuses = FEED_STATUSES;
  protected readonly typeLabel = typeLabel;
  protected readonly columns = ['select', 'thumb', 'title', 'type', 'author', 'status', 'createdAt', 'publishedAt', 'actions'];

  protected readonly filters = new FormGroup({
    search: new FormControl('', { nonNullable: true }),
    type: new FormControl('', { nonNullable: true }),
    status: new FormControl('', { nonNullable: true }),
    from: new FormControl<Date | null>(null),
    to: new FormControl<Date | null>(null),
  });

  protected readonly items = signal<Feed[]>([]);
  protected readonly total = signal(0);
  protected readonly page = signal(1);
  protected readonly pageSize = signal(20);
  protected readonly sort = signal<{ field: string; direction: 'asc' | 'desc' }>({ field: 'createdAt', direction: 'desc' });
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly selected = signal<Set<string>>(new Set());
  protected readonly allSelected = computed(() => this.items().length > 0 && this.items().every((f) => this.selected().has(f.id)));
  protected readonly someSelected = computed(() => this.selected().size > 0 && !this.allSelected());

  constructor() {
    this.filters.valueChanges.pipe(debounceTime(300)).subscribe(() => {
      this.page.set(1);
      void this.load();
    });
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    const f = this.filters.getRawValue();
    const to = f.to ? new Date(f.to.getTime() + 86_399_999) : null; // include the whole end day
    try {
      const res = await this.api.list({
        search: f.search.trim(), type: f.type, status: f.status,
        created_from: f.from?.toISOString(), created_to: to?.toISOString(),
        sort: this.sort().field, direction: this.sort().direction, page: this.page(), page_size: this.pageSize(),
      });
      this.items.set(res.items);
      this.total.set(res.pagination.total_items);
      this.selected.set(new Set([...this.selected()].filter((id) => res.items.some((i) => i.id === id))));
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : 'Could not load feeds.');
    } finally {
      this.loading.set(false);
    }
  }

  protected onPage(e: PageEvent): void {
    this.page.set(e.pageIndex + 1);
    this.pageSize.set(e.pageSize);
    void this.load();
  }

  protected onSort(s: Sort): void {
    this.sort.set({ field: s.direction ? s.active : 'createdAt', direction: (s.direction || 'desc') as 'asc' | 'desc' });
    void this.load();
  }

  protected toggle(id: string): void {
    const next = new Set(this.selected());
    if (next.has(id)) next.delete(id);
    else next.add(id);
    this.selected.set(next);
  }

  protected toggleAll(): void {
    this.selected.set(this.allSelected() ? new Set() : new Set(this.items().map((i) => i.id)));
  }

  protected clearSelection(): void {
    this.selected.set(new Set());
  }

  protected resetFilters(): void {
    this.filters.reset({ search: '', type: '', status: '', from: null, to: null });
  }

  protected async bulk(action: BulkAction): Promise<void> {
    const ids = [...this.selected()];
    if (!ids.length) return;
    const verb = { publish: 'Publish', unpublish: 'Unpublish', archive: 'Archive', delete: 'Delete' }[action];
    const ok = await this.confirm.ask({
      title: `${verb} ${ids.length} item${ids.length === 1 ? '' : 's'}?`,
      message: action === 'delete' ? 'This permanently deletes the selected feeds and their uploaded files.' : `The selected feeds will be ${verb.toLowerCase()}ed.`,
      confirmLabel: verb, danger: action === 'delete', typeToConfirm: action === 'delete' ? 'DELETE' : undefined,
    });
    if (!ok.confirmed) return;
    try {
      const res = await this.api.bulk(ids, action);
      this.notify.success(`${verb}: ${res.done.length} done${res.failed.length ? `, ${res.failed.length} failed` : ''}.`);
      this.selected.set(new Set());
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected async act(feed: Feed, action: 'publish' | 'unpublish' | 'archive' | 'delete'): Promise<void> {
    if (action === 'delete') {
      const ok = await this.confirm.ask({ title: 'Delete this feed?', message: `“${feed.title}” and its uploaded files will be permanently deleted.`, confirmLabel: 'Delete', danger: true });
      if (!ok.confirmed) return;
    }
    try {
      if (action === 'delete') await this.api.remove(feed.id);
      else await this.api[action](feed.id);
      this.notify.success({ publish: 'Published.', unpublish: 'Unpublished.', archive: 'Archived.', delete: 'Deleted.' }[action]);
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected open(feed: Feed): void {
    void this.router.navigate(['/feeds', feed.id]);
  }
}
