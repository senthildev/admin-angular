import { Component, computed, inject, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIcon } from '@angular/material/icon';
import { MatInput } from '@angular/material/input';
import { MatTooltip } from '@angular/material/tooltip';
import { NotifyService } from '../../core/services/notify.service';
import { ApiClient, ClientWithSecret, DeveloperApi, ScopeModule, copyText } from './developer.api';

export interface ClientDialogData {
  client: ApiClient | null;
  scopes: ScopeModule[];
}

/** Create or edit an API client: name, description and the permissions it may use. */
@Component({
  selector: 'adm-client-dialog',
  imports: [ReactiveFormsModule, MatDialogModule, MatButton, MatCheckbox, MatFormFieldModule, MatInput],
  template: `
    <h2 mat-dialog-title>{{ data.client ? 'Edit ' + data.client.name : 'New API client' }}</h2>
    <form [formGroup]="form" (submit)="$event.preventDefault(); save()">
      <mat-dialog-content class="content">
        <mat-form-field>
          <mat-label>Name</mat-label>
          <input matInput formControlName="name" maxlength="80" placeholder="e.g. Android app" />
          <mat-error>Give the client a name.</mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Description (optional)</mat-label>
          <textarea matInput formControlName="description" rows="2" maxlength="300" placeholder="Who uses it and for what"></textarea>
        </mat-form-field>

        <div class="perms-head">
          <h3>Permissions</h3>
          <span class="adm-muted">{{ selected().size }} selected</span>
        </div>
        <p class="adm-muted small">The app can call only the endpoints these permissions allow. Give it the least it needs.</p>
        <div class="modules">
          @for (m of data.scopes; track m.module) {
            <fieldset>
              <legend>
                <mat-checkbox [checked]="allOn(m)" [indeterminate]="someOn(m)" (change)="toggleModule(m, $event.checked)">{{ m.label }}</mat-checkbox>
              </legend>
              <div class="actions">
                @for (p of m.permissions; track p) {
                  <mat-checkbox [checked]="selected().has(p)" (change)="toggle(p, $event.checked)">{{ action(p) }}</mat-checkbox>
                }
              </div>
            </fieldset>
          }
        </div>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancel</button>
        <button mat-flat-button type="submit" [disabled]="form.invalid || busy()">{{ busy() ? 'Saving…' : data.client ? 'Save' : 'Create client' }}</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    .content { display: grid; gap: 2px; min-width: min(560px, calc(100vw - 80px)); }
    .perms-head { display: flex; align-items: baseline; justify-content: space-between; margin-top: 6px; h3 { margin: 0; font-size: 15px; } }
    .small { margin: 2px 0 10px; font-size: 13px; }
    .modules { display: grid; gap: 8px; }
    fieldset { margin: 0; padding: 4px 12px 8px; border: 1px solid var(--adm-border); border-radius: var(--adm-radius); }
    legend { padding: 0 4px; font-weight: 600; }
    .actions { display: flex; flex-wrap: wrap; gap: 0 12px; padding-left: 28px; }
  `,
})
export class ClientDialog {
  protected readonly data = inject<ClientDialogData>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<ClientDialog, ApiClient | ClientWithSecret>);
  private readonly api = inject(DeveloperApi);
  private readonly notify = inject(NotifyService);

  protected readonly busy = signal(false);
  protected readonly selected = signal(new Set(this.data.client?.permissions ?? []));
  protected readonly form = new FormGroup({
    name: new FormControl(this.data.client?.name ?? '', { nonNullable: true, validators: [Validators.required, Validators.maxLength(80)] }),
    description: new FormControl(this.data.client?.description ?? '', { nonNullable: true, validators: [Validators.maxLength(300)] }),
  });

  protected action(p: string): string {
    const a = p.split('.')[1] ?? p;
    return a === 'manage_settings' ? 'Manage settings' : a.charAt(0).toUpperCase() + a.slice(1);
  }
  protected allOn(m: ScopeModule): boolean {
    return m.permissions.every((p) => this.selected().has(p));
  }
  protected someOn(m: ScopeModule): boolean {
    return !this.allOn(m) && m.permissions.some((p) => this.selected().has(p));
  }
  protected toggle(p: string, on: boolean): void {
    const next = new Set(this.selected());
    if (on) next.add(p);
    else next.delete(p);
    this.selected.set(next);
  }
  protected toggleModule(m: ScopeModule, on: boolean): void {
    const next = new Set(this.selected());
    for (const p of m.permissions) {
      if (on) next.add(p);
      else next.delete(p);
    }
    this.selected.set(next);
  }

  async save(): Promise<void> {
    if (this.form.invalid) return;
    this.busy.set(true);
    const body = { ...this.form.getRawValue(), permissions: [...this.selected()] };
    try {
      const out = this.data.client ? await this.api.update(this.data.client.id, body) : await this.api.create(body);
      this.ref.close(out);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }
}

/** Shows a new client ID + secret once, with copy buttons. */
@Component({
  selector: 'adm-secret-dialog',
  imports: [MatDialogModule, MatButton, MatIconButton, MatIcon, MatTooltip],
  template: `
    <h2 mat-dialog-title>{{ data.rotated ? 'New secret for ' : 'Credentials for ' }}{{ data.result.client.name }}</h2>
    <mat-dialog-content class="content">
      <p class="warn"><mat-icon>warning</mat-icon>
        <span>Copy the secret now and share it securely. It is shown <strong>only once</strong>; if it's lost, rotate it to get a new one.</span></p>
      @for (row of rows(); track row.label) {
        <div class="field">
          <span class="label">{{ row.label }}</span>
          <div class="value">
            <code>{{ row.value }}</code>
            <button mat-icon-button type="button" (click)="copy(row)" [matTooltip]="copied() === row.label ? 'Copied' : 'Copy'" [attr.aria-label]="'Copy ' + row.label">
              <mat-icon>{{ copied() === row.label ? 'check' : 'content_copy' }}</mat-icon>
            </button>
          </div>
        </div>
      }
      <div class="field">
        <span class="label">Token endpoint</span>
        <div class="value"><code>POST {{ tokenUrl }}</code></div>
      </div>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-stroked-button type="button" (click)="copyAll()"><mat-icon>content_copy</mat-icon> Copy all</button>
      <button mat-flat-button type="button" mat-dialog-close>I've saved it</button>
    </mat-dialog-actions>
  `,
  styles: `
    .content { display: grid; gap: 14px; min-width: min(560px, calc(100vw - 80px)); }
    .warn { display: flex; gap: 10px; margin: 0; padding: 12px 14px; border-radius: var(--adm-radius); background: var(--adm-warning-soft); font-size: 13.5px;
      mat-icon { flex: none; color: var(--adm-warning); } }
    .field { display: grid; gap: 4px; }
    .label { font-size: 12.5px; font-weight: 600; color: var(--adm-text-muted); }
    .value { display: flex; align-items: center; gap: 4px; padding: 4px 4px 4px 12px; border: 1px solid var(--adm-border); border-radius: var(--adm-radius-sm); background: var(--adm-bg); }
    code { flex: 1; min-width: 0; overflow-wrap: anywhere; font-family: var(--adm-mono); font-size: 13px; }
  `,
})
export class SecretDialog {
  protected readonly data = inject<{ result: ClientWithSecret; rotated?: boolean; tokenUrl: string }>(MAT_DIALOG_DATA);
  protected readonly tokenUrl = this.data.tokenUrl;
  protected readonly copied = signal('');
  protected readonly rows = computed(() => [
    { label: 'Client ID', value: this.data.result.client.clientId },
    { label: 'Client secret', value: this.data.result.clientSecret },
  ]);

  protected async copy(row: { label: string; value: string }): Promise<void> {
    if (await copyText(row.value)) this.copied.set(row.label);
  }

  protected async copyAll(): Promise<void> {
    const text = `client_id=${this.data.result.client.clientId}\nclient_secret=${this.data.result.clientSecret}\ntoken_url=${this.tokenUrl}`;
    if (await copyText(text)) this.copied.set('all');
  }
}
