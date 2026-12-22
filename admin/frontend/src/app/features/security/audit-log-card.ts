import { Component, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { MatTableModule } from '@angular/material/table';
import { MatPaginator, PageEvent } from '@angular/material/paginator';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatButton } from '@angular/material/button';
import { ApiService } from '../../core/services/api.service';
import { PageResult } from '../../core/models/api.models';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';

interface AuditEntry {
  id: string;
  action: string;
  actorEmail: string;
  resourceType: string;
  resourceId: string;
  summary: string;
  severity: string;
  ip: string;
  createdAt: string;
}

/** Audit trail (users with audit.view). Read-only. */
@Component({
  selector: 'adm-audit-log-card',
  imports: [ReactiveFormsModule, DatePipe, MatTableModule, MatPaginator, MatFormField, MatLabel, MatInput, MatSelect, MatOption, MatDatepickerModule, MatButton, StatusChip, StateView],
  providers: [provideNativeDateAdapter()],
  template: `
    <section class="adm-card">
      <div class="adm-card__head"><h2>Audit log</h2><span class="adm-muted small">Who did what, and when</span></div>
      <form class="adm-filters" [formGroup]="filters" (ngSubmit)="search()">
        <mat-form-field><mat-label>Action</mat-label><input matInput formControlName="action" placeholder="e.g. auth.login_failed" /></mat-form-field>
        <mat-form-field><mat-label>Severity</mat-label>
          <mat-select formControlName="severity"><mat-option value="">Any</mat-option><mat-option value="info">Info</mat-option>
            <mat-option value="warning">Warning</mat-option><mat-option value="critical">Critical</mat-option></mat-select></mat-form-field>
        <mat-form-field><mat-label>Date range</mat-label>
          <mat-date-range-input [rangePicker]="picker">
            <input matStartDate formControlName="start" placeholder="Start" /><input matEndDate formControlName="end" placeholder="End" />
          </mat-date-range-input>
          <mat-datepicker-toggle matIconSuffix [for]="picker" /><mat-date-range-picker #picker />
        </mat-form-field>
        <div class="go"><button mat-stroked-button type="submit">Apply</button></div>
      </form>
      @if (error()) {
        <adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" />
      } @else if (page() && !page()!.items.length) {
        <adm-state title="No matching events" />
      } @else {
        <div class="adm-table-wrap">
          <table mat-table [dataSource]="page()?.items ?? []">
            <ng-container matColumnDef="createdAt"><th mat-header-cell *matHeaderCellDef>Time</th>
              <td mat-cell *matCellDef="let e">{{ e.createdAt | date: 'd MMM, h:mm:ss a' }}</td></ng-container>
            <ng-container matColumnDef="actor"><th mat-header-cell *matHeaderCellDef>Actor</th>
              <td mat-cell *matCellDef="let e">{{ e.actorEmail || 'System / anonymous' }}</td></ng-container>
            <ng-container matColumnDef="action"><th mat-header-cell *matHeaderCellDef>Action</th>
              <td mat-cell *matCellDef="let e"><span class="adm-mono">{{ e.action }}</span><div class="adm-muted small">{{ e.summary }}</div></td></ng-container>
            <ng-container matColumnDef="severity"><th mat-header-cell *matHeaderCellDef>Severity</th>
              <td mat-cell *matCellDef="let e"><adm-status-chip [status]="e.severity" [tone]="e.severity === 'info' ? 'neutral' : e.severity === 'warning' ? 'warning' : 'error'" /></td></ng-container>
            <ng-container matColumnDef="ip"><th mat-header-cell *matHeaderCellDef>IP</th>
              <td mat-cell *matCellDef="let e" class="adm-mono">{{ e.ip || '—' }}</td></ng-container>
            <tr mat-header-row *matHeaderRowDef="columns"></tr>
            <tr mat-row *matRowDef="let row; columns: columns"></tr>
          </table>
        </div>
        <mat-paginator [length]="page()?.pagination?.total_items ?? 0" [pageSize]="pageSize" [pageSizeOptions]="[10, 25, 50]" [pageIndex]="pageIndex" (page)="onPage($event)" />
      }
    </section>
  `,
  styles: `.small { font-size: 12px; } .go { display: flex; align-items: center; padding-bottom: 20px; }`,
})
export class AuditLogCard {
  private readonly api = inject(ApiService);
  protected readonly columns = ['createdAt', 'actor', 'action', 'severity', 'ip'];
  protected readonly page = signal<PageResult<AuditEntry> | null>(null);
  protected readonly error = signal('');
  protected pageIndex = 0;
  protected pageSize = 10;
  protected readonly filters = new FormGroup({
    action: new FormControl('', { nonNullable: true }),
    severity: new FormControl('', { nonNullable: true }),
    start: new FormControl<Date | null>(null),
    end: new FormControl<Date | null>(null),
  });

  constructor() {
    void this.load();
  }

  protected search(): void {
    this.pageIndex = 0;
    void this.load();
  }

  protected onPage(e: PageEvent): void {
    this.pageIndex = e.pageIndex;
    this.pageSize = e.pageSize;
    void this.load();
  }

  async load(): Promise<void> {
    const f = this.filters.getRawValue();
    const iso = (d: Date | null) => (d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : '');
    try {
      this.page.set(await this.api.get<PageResult<AuditEntry>>('/audit', {
        page: this.pageIndex + 1, page_size: this.pageSize, action: f.action.trim(), severity: f.severity, start: iso(f.start), end: iso(f.end),
      }));
      this.error.set('');
    } catch {
      this.error.set('The audit log could not be loaded.');
    }
  }
}
