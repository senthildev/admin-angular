import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatIcon } from '@angular/material/icon';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatDatepickerToggle, MatDateRangeInput, MatDateRangePicker, MatEndDate, MatStartDate } from '@angular/material/datepicker';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatTableModule } from '@angular/material/table';
import { MatTooltip } from '@angular/material/tooltip';
import { AuthService } from '../../core/auth/auth.service';
import { PageHeader } from '../../shared/components/page-header';
import { StatCard } from '../../shared/components/stat-card';
import { StatusChip } from '../../shared/components/status-chip';
import { StateView } from '../../shared/components/state';
import { Chart } from '../../shared/components/chart';
import { AdminUser } from '../users/users-api';
import { UserAvatar } from '../users/user-avatar';
import { DashboardApi, DashboardCharts, DashboardSummary, RangeKey, UpcomingItem } from './dashboard-api';

function iso(d: Date | null): string {
  return d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : '';
}

function shortLabel(isoDate: string, span: number): string {
  const d = new Date(`${isoDate}T00:00:00`);
  return d.toLocaleDateString(undefined, span > 31 ? { month: 'short', day: 'numeric' } : { day: 'numeric', month: 'short' });
}

@Component({
  selector: 'adm-dashboard-page',
  imports: [
    DatePipe, ReactiveFormsModule, RouterLink, MatButton, MatIconButton, MatButtonToggleGroup, MatButtonToggle, MatIcon, MatFormField, MatLabel,
    MatDateRangeInput, MatDateRangePicker, MatDatepickerToggle, MatStartDate, MatEndDate, MatTableModule, MatTooltip,
    PageHeader, StatCard, StatusChip, StateView, Chart, UserAvatar,
  ],
  providers: [provideNativeDateAdapter()],
  templateUrl: './dashboard-page.html',
  styleUrl: './dashboard-page.scss',
})
export class DashboardPage {
  private readonly api = inject(DashboardApi);
  protected readonly auth = inject(AuthService);

  protected readonly summary = signal<DashboardSummary | null>(null);
  protected readonly summaryError = signal('');
  protected readonly charts = signal<DashboardCharts | null>(null);
  protected readonly chartsLoading = signal(true);
  protected readonly chartsError = signal('');
  protected readonly recent = signal<AdminUser[] | null>(null);
  protected readonly recentError = signal('');
  protected readonly upcoming = signal<UpcomingItem[] | null>(null);
  protected readonly upcomingError = signal('');
  protected readonly range = signal<RangeKey>('30d');
  protected readonly custom = new FormGroup({ start: new FormControl<Date | null>(null), end: new FormControl<Date | null>(null) });
  protected readonly greeting = computed(() => {
    const h = new Date().getHours();
    const name = (this.auth.me()?.displayName || '').split(' ')[0];
    return `${h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'}${name ? ', ' + name : ''}`;
  });

  protected readonly labels = computed(() => {
    const c = this.charts();
    return c ? c.labels.map((l) => shortLabel(l, c.labels.length)) : [];
  });
  protected readonly recentColumns = ['user', 'email', 'registeredAt', 'verification', 'status', 'view'];

  constructor() {
    void this.refresh();
    this.custom.valueChanges.subscribe((v) => {
      if (this.range() === 'custom' && v.start && v.end) void this.loadCharts();
    });
  }

  async refresh(): Promise<void> {
    void this.loadSummary();
    void this.loadCharts();
    void this.loadRecent();
    void this.loadUpcoming();
  }

  protected setRange(r: RangeKey): void {
    this.range.set(r);
    if (r !== 'custom' || (this.custom.value.start && this.custom.value.end)) void this.loadCharts();
  }

  private async loadSummary(): Promise<void> {
    this.summaryError.set('');
    try {
      this.summary.set(await this.api.summary());
    } catch (e) {
      this.summaryError.set(e instanceof Error ? e.message : 'Could not load metrics.');
    }
  }

  async loadCharts(): Promise<void> {
    this.chartsLoading.set(true);
    this.chartsError.set('');
    try {
      const r = this.range();
      this.charts.set(r === 'custom' ? await this.api.charts(r, iso(this.custom.value.start ?? null), iso(this.custom.value.end ?? null)) : await this.api.charts(r));
    } catch (e) {
      this.chartsError.set(e instanceof Error ? e.message : 'Could not load charts.');
    } finally {
      this.chartsLoading.set(false);
    }
  }

  async loadRecent(): Promise<void> {
    this.recentError.set('');
    try {
      this.recent.set((await this.api.recentUsers()).items);
    } catch (e) {
      this.recentError.set(e instanceof Error ? e.message : 'Could not load users.');
    }
  }

  async loadUpcoming(): Promise<void> {
    this.upcomingError.set('');
    try {
      this.upcoming.set((await this.api.upcoming()).items);
    } catch (e) {
      this.upcomingError.set(e instanceof Error ? e.message : 'Could not load activities.');
    }
  }

  protected sum(values: (number | null)[] | null | undefined): number {
    return (values ?? []).reduce<number>((a, b) => a + (b ?? 0), 0);
  }
}
