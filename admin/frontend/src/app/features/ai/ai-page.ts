import { Component, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { MatTab, MatTabContent, MatTabGroup } from '@angular/material/tabs';
import { PageHeader } from '../../shared/components/page-header';
import { ModelConfigTab } from './model-config';
import { ObservabilityTab } from './observability';
import { BudgetTab } from './budget';
import { TestModelsTab } from './test-models';

const TABS = ['config', 'observability', 'budget', 'test'] as const;

/** Settings → AI Model: Model Config, Observability (with insights and threat scan), Budget alert, Test models. */
@Component({
  selector: 'adm-ai-page',
  imports: [PageHeader, MatTabGroup, MatTab, MatTabContent, ModelConfigTab, ObservabilityTab, BudgetTab, TestModelsTab],
  template: `
    <adm-page-header title="AI Model" subtitle="Providers, routing, spend and safety for every AI feature in the console." />
    <div class="adm-card">
      <mat-tab-group [selectedIndex]="index()" (selectedIndexChange)="select($event)" animationDuration="150ms" mat-stretch-tabs="false">
        <mat-tab label="Model Config"><ng-template matTabContent><div class="tab"><adm-ai-model-config /></div></ng-template></mat-tab>
        <mat-tab label="Observability"><ng-template matTabContent><div class="tab"><adm-ai-observability /></div></ng-template></mat-tab>
        <mat-tab label="Budget alert"><ng-template matTabContent><div class="tab"><adm-ai-budget /></div></ng-template></mat-tab>
        <mat-tab label="Test models"><ng-template matTabContent><div class="tab"><adm-ai-test-models /></div></ng-template></mat-tab>
      </mat-tab-group>
    </div>
  `,
  styles: `.tab { padding: 20px; } @media (max-width: 599px) { .tab { padding: 14px 12px; } }`,
})
export class AiPage {
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  protected readonly index = signal(Math.max(0, TABS.indexOf((this.route.snapshot.queryParamMap.get('tab') ?? 'config') as (typeof TABS)[number])));

  protected select(i: number): void {
    this.index.set(i);
    void this.router.navigate([], { queryParams: { tab: TABS[i] }, queryParamsHandling: 'merge', replaceUrl: true });
  }
}
