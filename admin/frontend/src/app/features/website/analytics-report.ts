import { Component, computed, inject, input, signal } from '@angular/core';
import { DatePipe, DecimalPipe, PercentPipe } from '@angular/common';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatFormField, MatLabel } from '@angular/material/form-field';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { ApiService } from '../../core/services/api.service';
import { Chart, ChartSeries } from '../../shared/components/chart';
import { StateView } from '../../shared/components/state';

interface Overview {
  configured: boolean;
  available?: boolean;
  reason?: string;
  totals?: Record<string, number | null>;
  changePct?: Record<string, number | null>;
  series?: { date: string; activeUsers: number; sessions: number; pageViews: number }[];
  lastRefreshedAt?: string;
}
interface TableReport {
  configured: boolean;
  available?: boolean;
  reason?: string;
  rows?: Record<string, string | number>[];
}

const CARDS = [
  { key: 'activeUsers', label: 'Active users', icon: 'group', format: 'number' },
  { key: 'newUsers', label: 'New users', icon: 'person_add', format: 'number' },
  { key: 'sessions', label: 'Sessions', icon: 'ads_click', format: 'number' },
  { key: 'screenPageViews', label: 'Page views', icon: 'visibility', format: 'number' },
  { key: 'engagementRate', label: 'Engagement rate', icon: 'favorite', format: 'percent' },
  { key: 'averageSessionDuration', label: 'Avg. session', icon: 'timer', format: 'duration' },
] as const;

/** GA4 reports through the admin API. Missing data shows as "not available", never zero. */
@Component({
  selector: 'adm-analytics-report',
  imports: [DatePipe, DecimalPipe, PercentPipe, ReactiveFormsModule, MatButton, MatIconButton, MatButtonToggle, MatButtonToggleGroup, MatDatepickerModule,
    MatFormField, MatLabel, MatIcon, MatTooltip, Chart, StateView],
  providers: [provideNativeDateAdapter()],
  templateUrl: './analytics-report.html',
  styleUrl: './analytics-report.scss',
})
export class AnalyticsReport {
  private readonly api = inject(ApiService);
  /** Bumped by the parent after analytics settings are saved. */
  readonly version = input(0);
  protected readonly cards = CARDS;
  protected readonly range = signal<'7d' | '30d' | '90d' | 'custom'>('30d');
  protected readonly custom = new FormGroup({ start: new FormControl<Date | null>(null), end: new FormControl<Date | null>(null) });
  protected readonly loading = signal(false);
  protected readonly overview = signal<Overview | null>(null);
  protected readonly pages = signal<TableReport | null>(null);
  protected readonly traffic = signal<TableReport | null>(null);
  protected readonly devices = signal<TableReport | null>(null);
  protected readonly geo = signal<TableReport | null>(null);
  protected readonly error = signal('');

  protected readonly labels = computed(() => (this.overview()?.series ?? []).map((s) => s.date.slice(5)));
  protected readonly series = computed<ChartSeries[]>(() => {
    const s = this.overview()?.series ?? [];
    return [
      { label: 'Active users', data: s.map((x) => x.activeUsers), color: '--adm-primary' },
      { label: 'Sessions', data: s.map((x) => x.sessions), color: '--adm-accent' },
    ];
  });
  protected readonly trafficSeries = computed<ChartSeries[]>(() => [{ label: 'Sessions', data: (this.traffic()?.rows ?? []).map((r) => Number(r['sessions'] ?? 0)) }]);
  protected readonly trafficLabels = computed(() => (this.traffic()?.rows ?? []).map((r) => String(r['sessionDefaultChannelGroup'])));
  protected readonly deviceSeries = computed<ChartSeries[]>(() => [{ label: 'Users', data: (this.devices()?.rows ?? []).map((r) => Number(r['activeUsers'] ?? 0)) }]);
  protected readonly deviceLabels = computed(() => (this.devices()?.rows ?? []).map((r) => String(r['deviceCategory'])));

  constructor() {
    void this.load();
  }

  protected setRange(r: '7d' | '30d' | '90d' | 'custom'): void {
    this.range.set(r);
    if (r !== 'custom') void this.load();
  }

  protected applyCustom(): void {
    if (this.custom.value.start && this.custom.value.end) void this.load();
  }

  async load(refresh = false): Promise<void> {
    const iso = (d: Date | null | undefined) => (d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : '');
    const params = this.range() === 'custom'
      ? { range: 'custom', start: iso(this.custom.value.start), end: iso(this.custom.value.end), refresh }
      : { range: this.range(), refresh };
    this.loading.set(true);
    this.error.set('');
    try {
      const [o, p, t, d, g] = await Promise.all([
        this.api.get<Overview>('/analytics/overview', params),
        this.api.get<TableReport>('/analytics/pages', params),
        this.api.get<TableReport>('/analytics/traffic', params),
        this.api.get<TableReport>('/analytics/devices', params),
        this.api.get<TableReport>('/analytics/geo', params),
      ]);
      this.overview.set(o);
      this.pages.set(p);
      this.traffic.set(t);
      this.devices.set(d);
      this.geo.set(g);
    } catch {
      this.error.set('Analytics reports could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  protected value(key: string): number | null {
    return this.overview()?.totals?.[key] ?? null;
  }

  protected delta(key: string): number | null {
    return this.overview()?.changePct?.[key] ?? null;
  }

  protected duration(sec: number | null): string {
    if (sec === null) return '—';
    const m = Math.floor(sec / 60);
    return `${m}m ${Math.round(sec % 60)}s`;
  }
}
