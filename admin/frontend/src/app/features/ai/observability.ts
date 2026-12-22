import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe, JsonPipe } from '@angular/common';
import { MatButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatIcon } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatTooltip } from '@angular/material/tooltip';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { StatCard } from '../../shared/components/stat-card';
import { StateView } from '../../shared/components/state';
import { StatusChip } from '../../shared/components/status-chip';
import { Chart, ChartSeries } from '../../shared/components/chart';
import { AiService } from './ai.service';
import { Insight, InsightKind, Observability, SecurityFinding, SecurityScan } from './ai.models';

type Range = '7d' | '30d' | '90d';

const INSIGHTS: { kind: InsightKind; label: string; icon: string; permission: string }[] = [
  { kind: 'website', label: 'Website summary', icon: 'language', permission: 'dashboard.view' },
  { kind: 'payments', label: 'Payment summary', icon: 'payments', permission: 'payment.view' },
  { kind: 'feeds', label: 'Feeds summary', icon: 'dynamic_feed', permission: 'feeds.view' },
  { kind: 'users', label: 'User behaviour', icon: 'group', permission: 'users.view' },
];

@Component({
  selector: 'adm-ai-observability',
  imports: [DatePipe, DecimalPipe, JsonPipe, MatButton, MatButtonToggle, MatButtonToggleGroup, MatIcon, MatTableModule, MatProgressSpinner, MatTooltip, StatCard, StateView, StatusChip, Chart],
  templateUrl: './observability.html',
  styleUrl: './ai.scss',
})
export class ObservabilityTab {
  private readonly ai = inject(AiService);
  private readonly notify = inject(NotifyService);
  protected readonly auth = inject(AuthService);

  protected readonly range = signal<Range>('30d');
  protected readonly data = signal<Observability | null>(null);
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly columns = ['createdAt', 'feature', 'provider', 'model', 'tokens', 'cost', 'latency', 'status'];

  protected readonly insightDefs = INSIGHTS;
  protected readonly insights = signal<Partial<Record<InsightKind, Insight | null>>>({});
  protected readonly insightBusy = signal<InsightKind | null>(null);
  protected readonly insightError = signal<Partial<Record<InsightKind, string>>>({});

  protected readonly findings = signal<SecurityFinding[]>([]);
  protected readonly lastScan = signal<SecurityScan | null>(null);
  protected readonly scanning = signal(false);
  protected readonly showClosed = signal(false);
  protected readonly visibleFindings = computed(() => this.findings().filter((f) => this.showClosed() || f.status === 'open'));
  protected readonly canCreate = computed(() => this.auth.can('ai.create'));
  protected readonly canScan = computed(() => this.auth.can('ai.create') || this.auth.can('security.edit'));

  protected readonly labels = computed(() => (this.data()?.daily ?? []).map((d) => d.date.slice(5)));
  protected readonly callSeries = computed<ChartSeries[]>(() => {
    const d = this.data()?.daily ?? [];
    return [
      { label: 'Calls', data: d.map((x) => x.calls), color: '--adm-primary' },
      { label: 'Errors', data: d.map((x) => x.errors), color: '--adm-error' },
    ];
  });
  protected readonly costSeries = computed<ChartSeries[]>(() => [{ label: 'Cost (USD)', data: (this.data()?.daily ?? []).map((x) => x.cost), color: '--adm-accent' }]);
  protected readonly providerLabels = computed(() => (this.data()?.byProvider ?? []).map((r) => r.name));
  protected readonly providerSeries = computed<ChartSeries[]>(() => [{ label: 'Calls', data: (this.data()?.byProvider ?? []).map((r) => r.calls) }]);

  constructor() {
    void this.load();
    void this.loadInsights();
    void this.loadThreats();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    this.error.set('');
    try {
      this.data.set(await this.ai.observability(this.range()));
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : 'Could not load usage.');
    } finally {
      this.loading.set(false);
    }
  }

  protected setRange(r: Range): void {
    this.range.set(r);
    void this.load();
  }

  async loadInsights(): Promise<void> {
    try {
      this.insights.set(await this.ai.insights());
    } catch {
      /* panel shows empty state */
    }
  }

  async regenerate(kind: InsightKind): Promise<void> {
    this.insightBusy.set(kind);
    this.insightError.update((e) => ({ ...e, [kind]: '' }));
    try {
      const out = await this.ai.generateInsight(kind);
      this.insights.update((i) => ({ ...i, [kind]: out }));
      void this.load();
    } catch (err) {
      this.insightError.update((e) => ({ ...e, [kind]: err instanceof Error ? err.message : 'Could not generate.' }));
    } finally {
      this.insightBusy.set(null);
    }
  }

  async loadThreats(): Promise<void> {
    try {
      const out = await this.ai.threats();
      this.findings.set(out.findings);
      this.lastScan.set(out.lastScan);
    } catch {
      /* empty state */
    }
  }

  async scan(): Promise<void> {
    this.scanning.set(true);
    try {
      const out = await this.ai.scan(24, true);
      this.lastScan.set(out);
      await this.loadThreats();
      this.notify.success(out.findingCount ? `${out.findingCount} findings.` : 'No suspicious activity found.');
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.scanning.set(false);
    }
  }

  async setStatus(f: SecurityFinding, status: SecurityFinding['status']): Promise<void> {
    try {
      await this.ai.setFindingStatus(f.id, status);
      this.findings.update((list) => list.map((x) => (x.id === f.id ? { ...x, status } : x)));
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected severityTone(s: string): 'error' | 'warning' | 'neutral' {
    return s === 'critical' || s === 'high' ? 'error' : s === 'medium' ? 'warning' : 'neutral';
  }

  protected money(v: number): string {
    return v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`;
  }
}
