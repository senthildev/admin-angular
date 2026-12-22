import { Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { MatTabsModule } from '@angular/material/tabs';
import { MatIcon } from '@angular/material/icon';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { AuthService } from '../../core/auth/auth.service';
import { ApiError } from '../../core/models/api.models';
import { CHANNEL_TYPES, ChannelConfig, ChannelType, ChannelsResponse } from './channels.models';
import { CHANNEL_META } from './channel-fields';
import { ChannelsService } from './channels.service';
import { ChannelConfigForm } from './channel-config';
import { TemplatesPanel } from './templates-panel';
import { Composer } from './composer';
import { MessageHistory } from './history';

type Tab = ChannelType | 'templates' | 'compose' | 'history';

/** Channel: provider configuration per channel, templates, unified composer and history. */
@Component({
  selector: 'adm-channels-page',
  imports: [MatTabsModule, MatIcon, PageHeader, StateView, ChannelConfigForm, TemplatesPanel, Composer, MessageHistory],
  template: `
    <adm-page-header title="Channel" subtitle="Email, SMS, WhatsApp and voice: configure providers, manage templates and send campaigns." />

    @if (error()) {
      <div class="adm-card"><adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" /></div>
    } @else if (!data()) {
      <div class="adm-card"><adm-state kind="loading" /></div>
    } @else {
      <div class="adm-card tabs-card">
        <mat-tab-group mat-stretch-tabs="false" [selectedIndex]="index()" (selectedIndexChange)="select($event)" animationDuration="150ms" dynamicHeight>
          @for (t of tabs(); track t.id) {
            <mat-tab>
              <ng-template mat-tab-label>
                <mat-icon class="tab-icon">{{ t.icon }}</mat-icon>{{ t.label }}
                @if (t.status) { <span class="dot" [class.is-on]="t.status === 'ready'" [attr.aria-label]="t.status === 'ready' ? 'configured' : 'not configured'"></span> }
              </ng-template>
              <div class="panel">
                @switch (t.id) {
                  @case ('templates') {
                    <adm-templates-panel [canCreate]="auth.can('channel.create')" [canEdit]="auth.can('channel.edit')" [canDelete]="auth.can('channel.delete')" />
                  }
                  @case ('compose') {
                    <adm-composer [configs]="data()!.items" (sent)="openHistory($event)" />
                  }
                  @case ('history') {
                    <adm-message-history [openId]="openCampaign()" />
                  }
                  @default {
                    <adm-channel-config [config]="config(t.id)" [providers]="providersFor(t.id)" [canEdit]="auth.can('channel.manage_settings')" (saved)="onSaved($event)" />
                  }
                }
              </div>
            </mat-tab>
          }
        </mat-tab-group>
      </div>
    }
  `,
  styles: `
    :host { display: grid; gap: 16px; min-width: 0; }
    .tabs-card { padding: 4px 0 0; overflow: hidden; min-width: 0; }
    .panel { padding: 20px; }
    @media (max-width: 599px) { .panel { padding: 12px; } }
    .tab-icon { margin-right: 8px; font-size: 20px; width: 20px; height: 20px; }
    .dot { width: 8px; height: 8px; margin-left: 8px; border-radius: 50%; background: var(--adm-border); }
    .dot.is-on { background: var(--adm-success); }
    ::ng-deep .adm-drawer-panel .mat-mdc-dialog-surface { border-radius: 0 !important; }
    ::ng-deep .adm-drawer-panel .mat-mdc-dialog-container { --mat-dialog-container-max-width: 100vw; }
  `,
})
export class ChannelsPage {
  private readonly svc = inject(ChannelsService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);

  protected readonly data = signal<ChannelsResponse | null>(null);
  protected readonly error = signal('');
  protected readonly active = signal<Tab>((this.route.snapshot.queryParamMap.get('tab') as Tab) || 'email');
  protected readonly openCampaign = signal<string | null>(this.route.snapshot.queryParamMap.get('campaign'));

  protected readonly tabs = computed(() => {
    const items = this.data()?.items ?? [];
    const list: { id: Tab; label: string; icon: string; status?: 'ready' | 'off' }[] = CHANNEL_TYPES.map((c) => {
      const cfg = items.find((x) => x.channel === c);
      return { id: c, label: CHANNEL_META[c].label, icon: CHANNEL_META[c].icon, status: cfg?.configured && cfg.enabled ? 'ready' : 'off' };
    });
    list.push({ id: 'templates', label: 'Templates', icon: 'description' });
    if (this.auth.can('channel.create')) list.push({ id: 'compose', label: 'Compose', icon: 'edit_square' });
    list.push({ id: 'history', label: 'History', icon: 'history' });
    return list;
  });
  protected readonly index = computed(() => Math.max(0, this.tabs().findIndex((t) => t.id === this.active())));

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    try {
      this.data.set(await this.svc.list());
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Channels could not be loaded.');
    }
  }

  protected providersFor(id: Tab) {
    return this.data()!.providers[id as ChannelType];
  }

  protected config(id: Tab): ChannelConfig {
    return this.data()!.items.find((c) => c.channel === id)!;
  }

  protected select(i: number): void {
    const t = this.tabs()[i];
    if (!t) return;
    this.active.set(t.id);
    void this.router.navigate([], { relativeTo: this.route, queryParams: { tab: t.id, campaign: null }, queryParamsHandling: 'merge', replaceUrl: true });
  }

  protected onSaved(cfg: ChannelConfig): void {
    this.data.update((d) => (d ? { ...d, items: d.items.map((c) => (c.channel === cfg.channel ? cfg : c)) } : d));
  }

  protected openHistory(campaignId: string): void {
    this.openCampaign.set(campaignId);
    this.active.set('history');
    void this.router.navigate([], { relativeTo: this.route, queryParams: { tab: 'history', campaign: campaignId }, replaceUrl: true });
  }
}
