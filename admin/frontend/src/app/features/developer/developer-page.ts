import { Component, computed, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIcon } from '@angular/material/icon';
import { MatMenu, MatMenuItem, MatMenuTrigger } from '@angular/material/menu';
import { MatTab, MatTabGroup } from '@angular/material/tabs';
import { MatTooltip } from '@angular/material/tooltip';
import { firstValueFrom } from 'rxjs';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { StatusChip } from '../../shared/components/status-chip';
import { ApiReference } from './api-reference';
import { ClientDialog, SecretDialog } from './client-dialogs';
import { ApiClient, ClientWithSecret, DeveloperApi, OpenApiDoc, ScopeModule, copyText } from './developer.api';

/** API & Integrations: client credentials for app developers, the API reference and a quick start. */
@Component({
  selector: 'adm-developer-page',
  imports: [DatePipe, MatButton, MatIconButton, MatIcon, MatMenu, MatMenuItem, MatMenuTrigger, MatTab, MatTabGroup, MatTooltip,
    PageHeader, StateView, StatusChip, ApiReference],
  template: `
    <adm-page-header title="API & Integrations" subtitle="Credentials for mobile and partner apps, and the full API reference.">
      <button actions mat-stroked-button type="button" (click)="downloadSpec()" [disabled]="!spec()"><mat-icon>download</mat-icon> openapi.json</button>
    </adm-page-header>

    <mat-tab-group animationDuration="150ms" mat-stretch-tabs="false" [selectedIndex]="tab()" (selectedIndexChange)="tab.set($event)">
      <!-- Clients -->
      <mat-tab label="Clients">
        <div class="tab">
          <section class="adm-card">
            <div class="adm-card__head">
              <h2>API clients</h2>
              @if (auth.can('api.create')) {
                <button mat-flat-button type="button" (click)="openClient(null)" [disabled]="!scopes().length"><mat-icon>add</mat-icon> New client</button>
              }
            </div>
            @if (loadingClients()) {
              <adm-state kind="loading" />
            } @else if (clientsError()) {
              <adm-state kind="error" [message]="clientsError()" actionLabel="Try again" (action)="loadClients()" />
            } @else if (!clients().length) {
              <adm-state icon="key" title="No API clients yet"
                message="Create a client for each app (for example your Android app). You'll get a client ID and secret to share with its developers." />
            } @else {
              <ul class="clients">
                @for (c of clients(); track c.id) {
                  <li [class.is-off]="!c.active">
                    <div class="main">
                      <div class="title"><strong>{{ c.name }}</strong>
                        <adm-status-chip [status]="c.active ? 'active' : 'inactive'" [label]="c.active ? 'Active' : 'Deactivated'" /></div>
                      @if (c.description) { <p class="adm-muted">{{ c.description }}</p> }
                      <div class="id">
                        <code>{{ c.clientId }}</code>
                        <button mat-icon-button type="button" (click)="copy(c.clientId)" matTooltip="Copy client ID" aria-label="Copy client ID"><mat-icon>content_copy</mat-icon></button>
                      </div>
                      <div class="perms">
                        @for (p of c.permissions; track p) { <span class="perm">{{ p }}</span> }
                        @empty { <span class="adm-muted small">No permissions: can only identify itself.</span> }
                      </div>
                      <p class="meta adm-muted">Secret {{ c.secretHint }} · Created {{ c.createdAt | date: 'd MMM y' }}
                        @if (c.createdBy) { by {{ c.createdBy }} } · {{ c.lastUsedAt ? 'Last token ' + (c.lastUsedAt | date: 'd MMM y, h:mm a') : 'Never used' }}</p>
                    </div>
                    @if (auth.can('api.edit') || auth.can('api.delete')) {
                      <button mat-icon-button type="button" [matMenuTriggerFor]="menu" [attr.aria-label]="'Actions for ' + c.name"><mat-icon>more_vert</mat-icon></button>
                      <mat-menu #menu="matMenu" xPosition="before">
                        @if (auth.can('api.edit')) {
                          <button mat-menu-item type="button" (click)="openClient(c)"><mat-icon>edit</mat-icon> Edit permissions</button>
                          <button mat-menu-item type="button" (click)="rotate(c)"><mat-icon>autorenew</mat-icon> Rotate secret</button>
                          <button mat-menu-item type="button" (click)="setActive(c, !c.active)"><mat-icon>{{ c.active ? 'block' : 'check_circle' }}</mat-icon> {{ c.active ? 'Deactivate' : 'Activate' }}</button>
                        }
                        @if (auth.can('api.delete')) {
                          <button mat-menu-item type="button" class="danger" (click)="remove(c)"><mat-icon>delete</mat-icon> Delete</button>
                        }
                      </mat-menu>
                    }
                  </li>
                }
              </ul>
            }
          </section>
          <p class="adm-note note"><mat-icon>shield</mat-icon>
            <span>Anything built into a mobile app can be extracted from its install package, including the client secret. Give app clients
              only the permissions you'd be comfortable exposing (for example <code>feeds.view</code>), and rotate the secret if a build leaks.
              Keep write or user-management permissions for server-to-server integrations.</span></p>
        </div>
      </mat-tab>

      <!-- API reference -->
      <mat-tab label="API reference">
        <div class="tab">
          @if (loadingSpec()) {
            <div class="adm-card"><adm-state kind="loading" title="Loading the API reference…" /></div>
          } @else if (specError()) {
            <div class="adm-card"><adm-state kind="error" [message]="specError()" actionLabel="Try again" (action)="loadSpec()" /></div>
          } @else if (spec(); as doc) {
            <div class="adm-card ref">
              <p class="adm-muted intro">{{ doc.info.title }} {{ doc.info.version }} · Base URL <code>{{ baseUrl }}</code> ·
                Paths below are relative to the base URL.</p>
              <adm-api-reference [doc]="doc" />
            </div>
          }
        </div>
      </mat-tab>

      <!-- Getting started -->
      <mat-tab label="Getting started">
        <div class="tab adm-stack">
          <section class="adm-card guide">
            <h2>1. Get an access token</h2>
            <p>Exchange the client ID and secret for a token. Tokens last {{ ttlMinutes() }} minutes; request a new one when it expires (HTTP 401).</p>
            <div class="code"><pre>{{ tokenSnippet() }}</pre>
              <button mat-icon-button type="button" (click)="copy(tokenSnippet())" matTooltip="Copy" aria-label="Copy"><mat-icon>content_copy</mat-icon></button></div>
            <p class="adm-muted small">Response: <code>{{ '{' }}"access_token": "asat_…", "token_type": "Bearer", "expires_in": {{ ttlSeconds() }}, "scope": "feeds.view …"{{ '}' }}</code>.
              Form-encoded bodies and HTTP Basic authentication also work (standard OAuth 2.0 client credentials).</p>
          </section>
          <section class="adm-card guide">
            <h2>2. Call the API</h2>
            <p>Send the token as a bearer token. The client can call every endpoint marked <span class="tag">API client</span> in the reference that its permissions allow.</p>
            <div class="code"><pre>{{ callSnippet() }}</pre>
              <button mat-icon-button type="button" (click)="copy(callSnippet())" matTooltip="Copy" aria-label="Copy"><mat-icon>content_copy</mat-icon></button></div>
          </section>
          <section class="adm-card guide">
            <h2>3. Kotlin (Android) example</h2>
            <div class="code"><pre>{{ kotlinSnippet() }}</pre>
              <button mat-icon-button type="button" (click)="copy(kotlinSnippet())" matTooltip="Copy" aria-label="Copy"><mat-icon>content_copy</mat-icon></button></div>
          </section>
          <section class="adm-card guide">
            <h2>Errors</h2>
            <p>Every error uses the same envelope: <code>{{ '{' }}"error": {{ '{' }}"code", "message", "requestId"{{ '}}' }}</code>.
              <code>401 invalid_token</code>: expired or revoked token, so get a new one. <code>401 invalid_client</code>: wrong ID/secret or the client was
              deactivated. <code>403</code>: the client lacks the permission. <code>429</code>: too many requests, so back off and retry.</p>
          </section>
        </div>
      </mat-tab>
    </mat-tab-group>
  `,
  styles: `
    .tab { padding: 16px 0 0; display: grid; gap: var(--adm-gap); }
    .clients { list-style: none; margin: 0; padding: 0; }
    .clients li { display: flex; gap: 12px; align-items: flex-start; padding: 16px 20px; border-bottom: 1px solid var(--adm-border); }
    .clients li:last-child { border-bottom: 0; }
    .clients li.is-off .main { opacity: .7; }
    .main { flex: 1; min-width: 0; display: grid; gap: 6px; }
    .title { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; strong { font-size: 15px; font-weight: 600; } }
    .main p { margin: 0; }
    .id { display: flex; align-items: center; gap: 2px; code { font-family: var(--adm-mono); font-size: 13px; overflow-wrap: anywhere; } }
    .perms { display: flex; flex-wrap: wrap; gap: 6px; }
    .perm { padding: 2px 8px; border-radius: 999px; background: var(--adm-tint); color: var(--adm-primary-strong); font: 500 12px var(--adm-mono); }
    .small { font-size: 12.5px; }
    .meta { font-size: 12.5px; }
    .danger { color: var(--adm-error); }
    .note { display: flex; gap: 10px; align-items: flex-start; margin: 0; font-size: 13px; mat-icon { flex: none; color: var(--adm-primary-strong); }
      code { font-family: var(--adm-mono); font-size: 12px; } }
    .ref { padding: 16px 20px 20px; }
    .intro { margin: 0 0 12px; font-size: 13px; code { font-family: var(--adm-mono); color: var(--adm-text); } }
    .guide { padding: 18px 20px; display: grid; gap: 10px; h2 { margin: 0; font-size: 16px; } p { margin: 0; }
      code { font-family: var(--adm-mono); font-size: 12.5px; } }
    .code { position: relative; border-radius: var(--adm-radius-sm); background: #0e1420; color: #e8eef8;
      pre { margin: 0; padding: 14px 48px 14px 16px; overflow-x: auto; font: 12.5px/1.6 var(--adm-mono); }
      button { position: absolute; top: 4px; right: 4px; color: #a3afc2; } }
    .tag { padding: 1px 8px; border-radius: 999px; background: var(--adm-tint); color: var(--adm-primary-strong); font-size: 12px; font-weight: 600; }
  `,
})
export class DeveloperPage {
  private readonly api = inject(DeveloperApi);
  private readonly dialog = inject(MatDialog);
  private readonly confirm = inject(ConfirmService);
  private readonly notify = inject(NotifyService);
  protected readonly auth = inject(AuthService);

  protected readonly baseUrl = this.api.baseUrl();
  protected readonly tab = signal(0);
  protected readonly clients = signal<ApiClient[]>([]);
  protected readonly scopes = signal<ScopeModule[]>([]);
  protected readonly ttlSeconds = signal(3600);
  protected readonly loadingClients = signal(true);
  protected readonly clientsError = signal('');
  protected readonly spec = signal<OpenApiDoc | null>(null);
  protected readonly loadingSpec = signal(true);
  protected readonly specError = signal('');

  protected readonly ttlMinutes = computed(() => Math.round(this.ttlSeconds() / 60));
  protected readonly tokenSnippet = computed(() =>
    `curl -X POST ${this.baseUrl}/oauth/token \\\n  -H "Content-Type: application/json" \\\n  -d '{"grant_type": "client_credentials", "client_id": "asc_…", "client_secret": "ass_…"}'`);
  protected readonly callSnippet = computed(() => `curl ${this.baseUrl}/feeds \\\n  -H "Authorization: Bearer asat_…"`);
  protected readonly kotlinSnippet = computed(() => `// OkHttp + org.json. Keep the secret out of source control (e.g. BuildConfig from local.properties).
val tokenJson = JSONObject()
    .put("grant_type", "client_credentials")
    .put("client_id", BuildConfig.ADMIN_API_CLIENT_ID)
    .put("client_secret", BuildConfig.ADMIN_API_CLIENT_SECRET)
val tokenReq = Request.Builder()
    .url("${this.baseUrl}/oauth/token")
    .post(tokenJson.toString().toRequestBody("application/json".toMediaType()))
    .build()
val token = JSONObject(client.newCall(tokenReq).execute().body!!.string()).getString("access_token")

val feeds = client.newCall(
    Request.Builder().url("${this.baseUrl}/feeds")
        .header("Authorization", "Bearer $token").build()
).execute()`);

  constructor() {
    void this.loadClients();
    void this.loadSpec();
  }

  async loadClients(): Promise<void> {
    this.loadingClients.set(true);
    this.clientsError.set('');
    try {
      const [list, scopes] = await Promise.all([this.api.clients(), this.api.scopes()]);
      this.clients.set(list.items);
      this.scopes.set(scopes.modules);
      this.ttlSeconds.set(scopes.tokenTtlSeconds);
    } catch (err) {
      this.clientsError.set(err instanceof ApiError ? err.message : 'API clients could not be loaded.');
    } finally {
      this.loadingClients.set(false);
    }
  }

  async loadSpec(): Promise<void> {
    this.loadingSpec.set(true);
    this.specError.set('');
    try {
      this.spec.set(await this.api.openapi());
    } catch (err) {
      this.specError.set(err instanceof ApiError ? err.message : 'The API reference could not be loaded.');
    } finally {
      this.loadingSpec.set(false);
    }
  }

  protected async openClient(client: ApiClient | null): Promise<void> {
    const ref = this.dialog.open(ClientDialog, { data: { client, scopes: this.scopes() }, width: '640px', maxWidth: 'calc(100vw - 24px)' });
    const out = (await firstValueFrom(ref.afterClosed())) as ApiClient | ClientWithSecret | undefined;
    if (!out) return;
    if ('clientSecret' in out) this.showSecret(out, false);
    else this.notify.success('Client updated.');
    await this.loadClients();
  }

  private showSecret(result: ClientWithSecret, rotated: boolean): void {
    this.dialog.open(SecretDialog, {
      data: { result, rotated, tokenUrl: `${this.baseUrl}/oauth/token` }, width: '620px', maxWidth: 'calc(100vw - 24px)', disableClose: true,
    });
  }

  protected async rotate(c: ApiClient): Promise<void> {
    const ok = await this.confirm.ask({
      title: `Rotate the secret of ${c.name}?`,
      message: 'A new secret is issued now. The current secret and every token issued with it stop working immediately, so the app needs the new secret.',
      confirmLabel: 'Rotate secret', danger: true,
    });
    if (!ok.confirmed) return;
    try {
      this.showSecret(await this.api.rotate(c.id), true);
      await this.loadClients();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected async setActive(c: ApiClient, active: boolean): Promise<void> {
    if (!active) {
      const ok = await this.confirm.ask({ title: `Deactivate ${c.name}?`, message: 'Its tokens stop working at once and it can\'t get new ones until you activate it again.', confirmLabel: 'Deactivate', danger: true });
      if (!ok.confirmed) return;
    }
    try {
      await this.api.update(c.id, { active });
      this.notify.success(active ? 'Client activated.' : 'Client deactivated.');
      await this.loadClients();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected async remove(c: ApiClient): Promise<void> {
    const ok = await this.confirm.ask({ title: `Delete ${c.name}?`, message: 'The client and its credentials are removed permanently. Apps using it stop working.', confirmLabel: 'Delete', danger: true });
    if (!ok.confirmed) return;
    try {
      await this.api.remove(c.id);
      this.notify.success('Client deleted.');
      await this.loadClients();
    } catch (err) {
      this.notify.error(err);
    }
  }

  protected async copy(text: string): Promise<void> {
    this.notify.success((await copyText(text)) ? 'Copied.' : 'Copy failed. Select the text instead.');
  }

  protected downloadSpec(): void {
    const doc = this.spec();
    if (!doc) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'admin-api-openapi.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
}
