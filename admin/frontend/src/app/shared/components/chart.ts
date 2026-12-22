import { Component, computed, inject, input } from '@angular/core';
import { BaseChartDirective, provideCharts, withDefaultRegisterables } from 'ng2-charts';
import type { ChartConfiguration, ChartType } from 'chart.js';
import { ThemeService, cssVar } from '../../core/services/theme.service';

export interface ChartSeries {
  label: string;
  data: (number | null)[];
  /** CSS variable name for the colour, e.g. '--adm-primary'. */
  color?: string;
}

const PALETTE = ['--adm-primary', '--adm-accent', '--adm-success', '--adm-warning', '--adm-secondary', '--adm-error'];

/** Chart.js chart that re-reads theme colours whenever the theme changes. */
@Component({
  selector: 'adm-chart',
  imports: [BaseChartDirective],
  // Registered here rather than at the root so Chart.js is only downloaded with pages that draw charts.
  providers: [provideCharts(withDefaultRegisterables())],
  template: `<div class="wrap" [style.height.px]="height()"><canvas baseChart [type]="type()" [data]="data()" [options]="options()" [attr.aria-label]="ariaLabel()" role="img"></canvas></div>`,
  styles: `.wrap { position: relative; width: 100%; }`,
})
export class Chart {
  private readonly theme = inject(ThemeService);
  readonly type = input<ChartType>('line');
  readonly labels = input<string[]>([]);
  readonly series = input<ChartSeries[]>([]);
  readonly height = input(260);
  readonly ariaLabel = input('Chart');
  readonly stacked = input(false);

  protected readonly data = computed<ChartConfiguration['data']>(() => {
    this.theme.version();
    const round = this.type() === 'doughnut' || this.type() === 'pie';
    return {
      labels: this.labels(),
      datasets: this.series().map((s, i) => {
        const c = cssVar(s.color ?? PALETTE[i % PALETTE.length]!);
        const colors = round ? this.series()[0]!.data.map((_, j) => cssVar(PALETTE[j % PALETTE.length]!)) : c;
        return {
          label: s.label, data: s.data, borderColor: round ? cssVar('--adm-surface') : c, backgroundColor: round ? colors : this.type() === 'line' ? `${c}22` : c,
          fill: this.type() === 'line', tension: 0.35, pointRadius: 0, pointHoverRadius: 4, borderWidth: round ? 2 : 2, borderRadius: this.type() === 'bar' ? 6 : 0,
          maxBarThickness: 28,
        };
      }),
    } as ChartConfiguration['data'];
  });

  protected readonly options = computed<ChartConfiguration['options']>(() => {
    this.theme.version();
    const text = cssVar('--adm-text-muted');
    const grid = cssVar('--adm-border');
    const round = this.type() === 'doughnut' || this.type() === 'pie';
    return {
      responsive: true, maintainAspectRatio: false, animation: { duration: 300 },
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: round || this.series().length > 1, position: 'bottom', labels: { color: text, usePointStyle: true, boxWidth: 8 } },
        tooltip: { backgroundColor: cssVar('--adm-text'), titleColor: cssVar('--adm-surface'), bodyColor: cssVar('--adm-surface'), padding: 10, cornerRadius: 8 } },
      scales: round ? {} : {
        x: { stacked: this.stacked(), grid: { display: false }, ticks: { color: text, maxRotation: 0, autoSkipPadding: 16 }, border: { color: grid } },
        y: { stacked: this.stacked(), beginAtZero: true, grid: { color: grid }, ticks: { color: text, precision: 0 }, border: { display: false } },
      },
      cutout: this.type() === 'doughnut' ? '68%' : undefined,
    } as ChartConfiguration['options'];
  });
}
