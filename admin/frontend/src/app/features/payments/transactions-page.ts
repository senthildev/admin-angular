import { Component, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatButton } from '@angular/material/button';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatFormField, MatLabel, MatPrefix, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatIcon } from '@angular/material/icon';
import { MatOption, MatSelect } from '@angular/material/select';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatSort, MatSortHeader, Sort } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { MatProgressBar } from '@angular/material/progress-bar';
import { debounceTime } from 'rxjs';
import { PageHeader } from '../../shared/components/page-header';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { GATEWAY_LABELS, PaymentsApi, STATUS_LABELS, Transaction, TxFilters, saveBlob } from './payments.api';
import { MoneyPipe } from './money.pipe';

function iso(d: Date | null): string | undefined {
  return d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : undefined;
}

@Component({
  selector: 'adm-transactions-page',
  imports: [DatePipe, ReactiveFormsModule, MatButton, MatDatepickerModule, MatFormField, MatLabel, MatPrefix, MatSuffix, MatInput, MatIcon, MatOption, MatSelect, MatPaginator, MatSort, MatSortHeader, MatTableModule, MatProgressBar, PageHeader, StatusChip, StateView, MoneyPipe],
  providers: [provideNativeDateAdapter()],
  template: `
    <adm-page-header title="Transactions" subtitle="Every checkout, with its verified gateway status.">
      <div actions>
        @if (auth.can('payment.export')) {
          <button mat-stroked-button type="button" (click)="exportCsv()" [disabled]="exporting()"><mat-icon>download</mat-icon> Export CSV</button>
        }
      </div>
    </adm-page-header>

    <section class="adm-card">
      <form class="adm-filters" [formGroup]="filters">
        <mat-form-field class="wide">
          <mat-label>Search</mat-label>
          <mat-icon matPrefix>search</mat-icon>
          <input matInput formControlName="q" placeholder="Transaction ID, order ID, email" />
        </mat-form-field>
        <mat-form-field>
          <mat-label>Gateway</mat-label>
          <mat-select formControlName="gateway">
            <mat-option value="">All</mat-option>
            @for (g of gatewayOptions; track g.id) { <mat-option [value]="g.id">{{ g.label }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Status</mat-label>
          <mat-select formControlName="status">
            <mat-option value="">All</mat-option>
            @for (s of statusOptions; track s.id) { <mat-option [value]="s.id">{{ s.label }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Currency</mat-label>
          <mat-select formControlName="currency">
            <mat-option value="">All</mat-option>
            @for (c of currencies; track c) { <mat-option [value]="c">{{ c }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Date range</mat-label>
          <mat-date-range-input [rangePicker]="picker">
            <input matStartDate formControlName="from" placeholder="From" />
            <input matEndDate formControlName="to" placeholder="To" />
          </mat-date-range-input>
          <mat-datepicker-toggle matIconSuffix [for]="picker" />
          <mat-date-range-picker #picker />
        </mat-form-field>
        <mat-form-field>
          <mat-label>Min amount</mat-label>
          <input matInput type="number" min="0" formControlName="min" />
        </mat-form-field>
        <mat-form-field>
          <mat-label>Max amount</mat-label>
          <input matInput type="number" min="0" formControlName="max" />
        </mat-form-field>
        <div class="reset"><button mat-button type="button" (click)="reset()">Clear filters</button></div>
      </form>

      @if (loading()) { <mat-progress-bar mode="indeterminate" /> }
      @if (error()) {
        <adm-state kind="error" [message]="error()" actionLabel="Try again" (action)="load()" />
      } @else if (!loading() && !rows().length) {
        <adm-state title="No transactions match" message="Try a wider date range or clear the filters." icon="receipt_long" />
      } @else {
        <div class="adm-table-wrap">
          <table mat-table [dataSource]="rows()" matSort [matSortActive]="sort().active" [matSortDirection]="sort().direction" (matSortChange)="onSort($event)">
            <ng-container matColumnDef="id">
              <th mat-header-cell *matHeaderCellDef>Transaction</th>
              <td mat-cell *matCellDef="let t"><span class="adm-mono">{{ t.id }}</span><span class="sub">{{ t.orderId || '—' }}</span></td>
            </ng-container>
            <ng-container matColumnDef="user">
              <th mat-header-cell *matHeaderCellDef>User</th>
              <td mat-cell *matCellDef="let t">{{ t.user?.name || '—' }}<span class="sub">{{ t.user?.email }}</span></td>
            </ng-container>
            <ng-container matColumnDef="gateway">
              <th mat-header-cell *matHeaderCellDef>Gateway</th>
              <td mat-cell *matCellDef="let t">{{ gatewayLabel(t.gateway) }} @if (t.mode === 'test') { <span class="test">test</span> }</td>
            </ng-container>
            <ng-container matColumnDef="amount">
              <th mat-header-cell *matHeaderCellDef mat-sort-header arrowPosition="before" class="r">Amount</th>
              <td mat-cell *matCellDef="let t" class="r">{{ t.amount | money: t.currency }}
                @if (t.refundedAmount) { <span class="sub">−{{ t.refundedAmount | money: t.currency }} refunded</span> }</td>
            </ng-container>
            <ng-container matColumnDef="method">
              <th mat-header-cell *matHeaderCellDef>Method</th>
              <td mat-cell *matCellDef="let t">{{ t.method || '—' }}</td>
            </ng-container>
            <ng-container matColumnDef="createdAt">
              <th mat-header-cell *matHeaderCellDef mat-sort-header>Date</th>
              <td mat-cell *matCellDef="let t">{{ t.createdAt | date: 'd MMM y, h:mm a' }}</td>
            </ng-container>
            <ng-container matColumnDef="status">
              <th mat-header-cell *matHeaderCellDef mat-sort-header>Status</th>
              <td mat-cell *matCellDef="let t"><adm-status-chip [status]="t.status" [label]="statusLabel(t.status)" />
                @if (t.flags?.length) { <mat-icon class="flag" title="Needs review">report</mat-icon> }</td>
            </ng-container>
            <ng-container matColumnDef="refund">
              <th mat-header-cell *matHeaderCellDef>Refund</th>
              <td mat-cell *matCellDef="let t">{{ t.refundStatus === 'none' ? '—' : t.refundStatus }}</td>
            </ng-container>
            <ng-container matColumnDef="actions">
              <th mat-header-cell *matHeaderCellDef><span class="visually-hidden">Actions</span></th>
              <td mat-cell *matCellDef="let t"><button mat-button type="button" (click)="open(t); $event.stopPropagation()">View</button></td>
            </ng-container>
            <tr mat-header-row *matHeaderRowDef="columns"></tr>
            <tr mat-row *matRowDef="let row; columns: columns" class="row" (click)="open(row)"></tr>
          </table>
        </div>
      }
      <mat-paginator [length]="total()" [pageIndex]="page() - 1" [pageSize]="pageSize()" [pageSizeOptions]="[10, 20, 50, 100]" (page)="onPage($event)" aria-label="Transactions pages" />
    </section>
  `,
  styles: `
    .wide { grid-column: span 2; }
    @media (max-width: 599px) { .wide { grid-column: auto; } }
    .reset { display: flex; align-items: center; padding-bottom: 12px; }
    .sub { display: block; font-size: 12px; color: var(--adm-text-muted); }
    .r { text-align: right !important; white-space: nowrap; }
    .row { cursor: pointer; }
    .test { font-size: 11px; padding: 1px 6px; border-radius: 6px; background: var(--adm-warning-soft); margin-left: 4px; }
    .flag { color: var(--adm-error); vertical-align: middle; font-size: 18px; width: 18px; height: 18px; }
    table { width: 100%; }
  `,
})
export class TransactionsPage {
  private readonly api = inject(PaymentsApi);
  private readonly router = inject(Router);
  private readonly notify = inject(NotifyService);
  protected readonly auth = inject(AuthService);

  protected readonly columns = ['id', 'user', 'gateway', 'amount', 'method', 'createdAt', 'status', 'refund', 'actions'];
  protected readonly gatewayOptions = Object.entries(GATEWAY_LABELS).map(([id, label]) => ({ id, label }));
  protected readonly statusOptions = Object.entries(STATUS_LABELS).map(([id, label]) => ({ id, label }));
  protected readonly currencies = ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD', 'AUD', 'CAD'];
  protected readonly rows = signal<Transaction[]>([]);
  protected readonly total = signal(0);
  protected readonly page = signal(1);
  protected readonly pageSize = signal(20);
  protected readonly sort = signal<{ active: string; direction: 'asc' | 'desc' }>({ active: 'createdAt', direction: 'desc' });
  protected readonly loading = signal(false);
  protected readonly exporting = signal(false);
  protected readonly error = signal('');

  protected readonly filters = new FormGroup({
    q: new FormControl('', { nonNullable: true }),
    gateway: new FormControl('', { nonNullable: true }),
    status: new FormControl('', { nonNullable: true }),
    currency: new FormControl('', { nonNullable: true }),
    from: new FormControl<Date | null>(null),
    to: new FormControl<Date | null>(null),
    min: new FormControl<number | null>(null),
    max: new FormControl<number | null>(null),
  });
  private seq = 0;

  constructor() {
    this.filters.valueChanges.pipe(debounceTime(300)).subscribe(() => {
      this.page.set(1);
      void this.load();
    });
    void this.load();
  }

  private params(): TxFilters {
    const f = this.filters.getRawValue();
    const toMinor = (v: number | null) => (v === null || v === undefined || (v as unknown) === '' ? undefined : Math.round(Number(v) * 100));
    return {
      q: f.q.trim().toLowerCase() || undefined, gateway: f.gateway || undefined, status: f.status || undefined,
      currency: f.currency || undefined, from: iso(f.from), to: iso(f.to), min_amount: toMinor(f.min), max_amount: toMinor(f.max),
    };
  }

  async load(): Promise<void> {
    const id = ++this.seq;
    this.loading.set(true);
    this.error.set('');
    try {
      const res = await this.api.transactions(this.params(), this.page(), this.pageSize(), this.sort().active, this.sort().direction);
      if (id !== this.seq) return;
      this.rows.set(res.items);
      this.total.set(res.pagination.total_items);
    } catch (err) {
      if (id !== this.seq) return;
      const msg = err instanceof ApiError ? err.message : 'Transactions could not be loaded.';
      this.error.set(/index/i.test(msg) ? 'This filter combination needs a database index that is still being built. Try fewer filters.' : msg);
    } finally {
      if (id === this.seq) this.loading.set(false);
    }
  }

  protected onPage(e: PageEvent): void {
    this.page.set(e.pageIndex + 1);
    this.pageSize.set(e.pageSize);
    void this.load();
  }

  protected onSort(s: Sort): void {
    this.sort.set({ active: s.direction ? s.active : 'createdAt', direction: (s.direction || 'desc') as 'asc' | 'desc' });
    this.page.set(1);
    void this.load();
  }

  protected reset(): void {
    this.filters.reset();
  }

  protected open(t: Transaction): void {
    void this.router.navigate(['/payments/transactions', t.id]);
  }

  protected async exportCsv(): Promise<void> {
    this.exporting.set(true);
    try {
      saveBlob(await this.api.exportCsv(this.params()), `transactions-${new Date().toISOString().slice(0, 10)}.csv`);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.exporting.set(false);
    }
  }

  protected gatewayLabel(g: string): string {
    return GATEWAY_LABELS[g as keyof typeof GATEWAY_LABELS] ?? g;
  }

  protected statusLabel(s: string): string {
    return STATUS_LABELS[s] ?? s;
  }
}
