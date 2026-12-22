import { Component, ElementRef, computed, inject, input, signal, viewChild } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatHint, MatLabel, MatError } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { MatChipListbox, MatChipOption } from '@angular/material/chips';
import { StateView } from '../../shared/components/state';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { NotifyService } from '../../core/services/notify.service';
import { ApiError } from '../../core/models/api.models';
import { CHANNEL_TYPES, ChannelType, MessageTemplate, RenderedPreview } from './channels.models';
import { CHANNEL_META } from './channel-fields';
import { ChannelsService } from './channels.service';

export const VARIABLES = ['name', 'firstName', 'email', 'phone'];

/** Saved message templates per channel, with allow-listed variables and live preview. */
@Component({
  selector: 'adm-templates-panel',
  imports: [DatePipe, ReactiveFormsModule, MatButton, MatIconButton, MatFormField, MatHint, MatLabel, MatError, MatInput, MatSelect, MatOption,
    MatIcon, MatTooltip, MatChipListbox, MatChipOption, StateView],
  template: `
    <div class="layout">
      <div class="adm-card list">
        <div class="adm-card__head">
          <h2>Templates</h2>
          @if (canCreate()) { <button mat-flat-button type="button" (click)="startNew()"><mat-icon>add</mat-icon> New template</button> }
        </div>
        <div class="filter">
          <mat-chip-listbox aria-label="Filter by channel" [value]="filter()" (change)="filter.set($event.value ?? '')">
            <mat-chip-option value="">All</mat-chip-option>
            @for (c of channels; track c) { <mat-chip-option [value]="c">{{ meta[c].label }}</mat-chip-option> }
          </mat-chip-listbox>
        </div>
        @if (loading()) {
          <adm-state kind="loading" />
        } @else if (error()) {
          <adm-state kind="error" [message]="error()" actionLabel="Retry" (action)="load()" />
        } @else if (!visible().length) {
          <adm-state icon="description" title="No templates yet" message="Templates keep wording consistent and let you reuse approved WhatsApp and DLT messages." />
        } @else {
          <ul class="items">
            @for (t of visible(); track t.id) {
              <li>
                <button type="button" class="item" [class.is-active]="editingId() === t.id" (click)="edit(t)">
                  <mat-icon>{{ meta[t.channel].icon }}</mat-icon>
                  <span class="item__text">
                    <strong>{{ t.name }}</strong>
                    <span class="adm-muted">{{ meta[t.channel].label }} · {{ t.updatedAt | date: 'd MMM yyyy' }}</span>
                  </span>
                </button>
                @if (canDelete()) {
                  <button mat-icon-button type="button" (click)="remove(t)" [attr.aria-label]="'Delete ' + t.name" matTooltip="Delete"><mat-icon>delete</mat-icon></button>
                }
              </li>
            }
          </ul>
        }
      </div>

      @if (editing()) {
        <form class="adm-card editor" [formGroup]="form" (ngSubmit)="save()">
          <div class="adm-card__head"><h2>{{ editingId() ? 'Edit template' : 'New template' }}</h2></div>
          <div class="adm-card__body grid">
            <div class="adm-form-grid">
              <mat-form-field>
                <mat-label>Channel</mat-label>
                <mat-select formControlName="channel">
                  @for (c of channels; track c) { <mat-option [value]="c">{{ meta[c].label }}</mat-option> }
                </mat-select>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Template name</mat-label>
                <input matInput formControlName="name" maxlength="80" />
                <mat-error>Name the template.</mat-error>
              </mat-form-field>
            </div>
            @if (form.controls.channel.value === 'email') {
              <mat-form-field>
                <mat-label>Subject</mat-label>
                <input matInput formControlName="subject" maxlength="200" />
              </mat-form-field>
            }
            <div class="vars">
              <span class="adm-muted">Insert:</span>
              @for (v of variables; track v) {
                <button type="button" class="var" (click)="insert(v)">{{ token(v) }}</button>
              }
            </div>
            <mat-form-field>
              <mat-label>{{ form.controls.channel.value === 'voice' ? 'Spoken message' : 'Message' }}</mat-label>
              <textarea #body matInput formControlName="body" rows="7" maxlength="5000"></textarea>
              <mat-hint align="end">{{ form.controls.body.value.length }} characters{{ form.controls.channel.value === 'sms' ? ' · ' + smsParts() + ' SMS part(s)' : '' }}</mat-hint>
            </mat-form-field>
            @if (form.controls.channel.value === 'sms') {
              <mat-form-field>
                <mat-label>DLT template / Flow ID (MSG91)</mat-label>
                <input matInput formControlName="dltTemplateId" class="adm-mono" />
                <mat-hint>Indian SMS must match a DLT-approved template. Leave empty for Twilio.</mat-hint>
              </mat-form-field>
            }
            @if (form.controls.channel.value === 'whatsapp') {
              <div class="wa" formGroupName="whatsapp">
                <p class="adm-muted small">WhatsApp only delivers business-initiated messages through templates approved in WhatsApp Manager. Enter the approved template's name and map its parameters.</p>
                <div class="adm-form-grid">
                  <mat-form-field>
                    <mat-label>Approved template name</mat-label>
                    <input matInput formControlName="name" class="adm-mono" placeholder="order_update" />
                    <mat-error>Lowercase letters, digits and underscores.</mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Language code</mat-label>
                    <input matInput formControlName="language" placeholder="en" />
                  </mat-form-field>
                </div>
                <div class="params">
                  @for (p of waParams.controls; track $index; let i = $index) {
                    <mat-form-field class="param">
                      <mat-label>{{ token(i + 1) }}</mat-label>
                      <mat-select [formControl]="p">
                        @for (v of variables; track v) { <mat-option [value]="v">{{ v }}</mat-option> }
                      </mat-select>
                    </mat-form-field>
                  }
                  <button mat-stroked-button type="button" (click)="addParam()" [disabled]="waParams.length >= 10"><mat-icon>add</mat-icon> Parameter</button>
                  @if (waParams.length) { <button mat-button type="button" (click)="waParams.removeAt(waParams.length - 1)">Remove last</button> }
                </div>
              </div>
            }
            @if (preview(); as p) {
              <div class="preview">
                <span class="preview__label">Preview (with your details)</span>
                @if (p.subject) { <strong>{{ p.subject }}</strong> }
                @if (p.html) { <div class="preview__html" [innerHTML]="p.html"></div> } @else { <p class="preview__text">{{ p.text }}</p> }
              </div>
            }
            @if (formError()) { <p class="err" role="alert">{{ formError() }}</p> }
            <div class="adm-actions">
              <button mat-button type="button" (click)="cancel()">Cancel</button>
              <button mat-stroked-button type="button" (click)="runPreview()">Preview</button>
              <button mat-flat-button type="submit" [disabled]="busy()">Save template</button>
            </div>
          </div>
        </form>
      }
    </div>
  `,
  styles: `
    .layout { display: grid; gap: var(--adm-gap); grid-template-columns: minmax(0, 1fr); align-items: start; }
    @media (min-width: 1100px) { .layout { grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.3fr); } }
    .filter { padding: 12px 20px 0; }
    .items { list-style: none; margin: 0; padding: 8px; display: grid; gap: 2px; }
    .items li { display: flex; align-items: center; gap: 4px; }
    .item { flex: 1; display: flex; gap: 12px; align-items: center; padding: 10px 12px; border: 0; border-radius: var(--adm-radius); background: none; text-align: left; cursor: pointer; color: var(--adm-text); font: inherit; }
    .item:hover, .item.is-active { background: var(--adm-primary-soft); }
    .item mat-icon { color: var(--adm-primary); }
    .item__text { display: grid; font-size: 13px; }
    .grid { display: grid; gap: 10px; }
    .vars { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 12.5px; }
    .var { border: 1px solid var(--adm-border); border-radius: 999px; padding: 3px 10px; background: var(--adm-surface); font-family: var(--adm-mono); font-size: 12px; cursor: pointer; color: var(--adm-text); }
    .var:hover { border-color: var(--adm-primary); color: var(--adm-primary-strong); }
    .wa { display: grid; gap: 8px; padding: 12px; border-radius: var(--adm-radius); background: var(--adm-neutral-soft); }
    .small { font-size: 12.5px; margin: 0; }
    .params { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .param { width: 150px; }
    .preview { display: grid; gap: 6px; padding: 14px; border: 1px solid var(--adm-border); border-radius: var(--adm-radius); background: var(--adm-surface); }
    .preview__label { font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--adm-text-muted); }
    .preview__text { white-space: pre-line; margin: 0; }
    .err { margin: 0; padding: 10px 12px; border-radius: var(--adm-radius); background: var(--adm-error-soft); font-size: 13px; }
  `,
})
export class TemplatesPanel {
  private readonly svc = inject(ChannelsService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly bodyEl = viewChild<ElementRef<HTMLTextAreaElement>>('body');

  readonly canCreate = input(false);
  readonly canEdit = input(false);
  readonly canDelete = input(false);

  protected readonly channels = CHANNEL_TYPES;
  protected readonly meta = CHANNEL_META;
  protected readonly variables = VARIABLES;
  protected readonly items = signal<MessageTemplate[]>([]);
  protected readonly filter = signal<'' | ChannelType>('');
  protected readonly visible = computed(() => this.items().filter((t) => !this.filter() || t.channel === this.filter()));
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly editing = signal(false);
  protected readonly editingId = signal<string | null>(null);
  protected readonly busy = signal(false);
  protected readonly formError = signal('');
  protected readonly preview = signal<RenderedPreview | null>(null);

  protected readonly waParams = new FormArray<FormControl<string>>([]);
  protected readonly form = new FormGroup({
    channel: new FormControl<ChannelType>('email', { nonNullable: true }),
    name: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(80)] }),
    subject: new FormControl('', { nonNullable: true }),
    body: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    dltTemplateId: new FormControl('', { nonNullable: true }),
    whatsapp: new FormGroup({
      name: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^[a-z0-9_]*$/)] }),
      language: new FormControl('en', { nonNullable: true }),
      params: this.waParams,
    }),
  });

  constructor() {
    void this.load();
  }

  async load(): Promise<void> {
    this.loading.set(true);
    try {
      this.items.set((await this.svc.templates()).items);
      this.error.set('');
    } catch (err) {
      this.error.set(err instanceof ApiError ? err.message : 'Templates could not be loaded.');
    } finally {
      this.loading.set(false);
    }
  }

  protected token(v: string | number): string {
    return `{{${v}}}`;
  }

  protected smsParts(): number {
    const n = this.form.controls.body.value.length;
    return n <= 160 ? 1 : Math.ceil(n / 153);
  }

  protected startNew(): void {
    this.editingId.set(null);
    this.waParams.clear();
    this.form.reset({ channel: this.filter() || 'email', name: '', subject: '', body: '', dltTemplateId: '', whatsapp: { name: '', language: 'en' } });
    this.preview.set(null);
    this.formError.set('');
    this.editing.set(true);
  }

  protected edit(t: MessageTemplate): void {
    if (!this.canEdit()) return;
    this.editingId.set(t.id);
    this.waParams.clear();
    for (const p of t.whatsapp?.params ?? []) this.waParams.push(new FormControl(p, { nonNullable: true }));
    this.form.reset({ channel: t.channel, name: t.name, subject: t.subject, body: t.body, dltTemplateId: t.dltTemplateId,
      whatsapp: { name: t.whatsapp?.name ?? '', language: t.whatsapp?.language ?? 'en' } });
    this.preview.set(null);
    this.formError.set('');
    this.editing.set(true);
  }

  protected cancel(): void {
    this.editing.set(false);
    this.editingId.set(null);
  }

  protected addParam(): void {
    this.waParams.push(new FormControl('name', { nonNullable: true }));
  }

  protected insert(v: string): void {
    const el = this.bodyEl()?.nativeElement;
    const ctrl = this.form.controls.body;
    const token = `{{${v}}}`;
    if (!el) {
      ctrl.setValue(ctrl.value + token);
      return;
    }
    const start = el.selectionStart ?? ctrl.value.length;
    const end = el.selectionEnd ?? start;
    ctrl.setValue(ctrl.value.slice(0, start) + token + ctrl.value.slice(end));
    queueMicrotask(() => {
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  }

  private payload() {
    const v = this.form.getRawValue();
    return {
      channel: v.channel, name: v.name.trim(), subject: v.channel === 'email' ? v.subject : '', body: v.body,
      dltTemplateId: v.channel === 'sms' ? v.dltTemplateId : '',
      whatsapp: v.channel === 'whatsapp' ? { name: v.whatsapp.name, language: v.whatsapp.language || 'en', params: this.waParams.getRawValue() } : null,
    };
  }

  async runPreview(): Promise<void> {
    const p = this.payload();
    try {
      const out = await this.svc.preview([p.channel], { [p.channel]: { subject: p.subject, body: p.body, whatsapp: p.whatsapp, dltTemplateId: p.dltTemplateId } });
      this.preview.set(out[p.channel] ?? null);
      this.formError.set('');
    } catch (err) {
      this.formError.set(err instanceof ApiError ? err.message : 'Preview failed.');
    }
  }

  async save(): Promise<void> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    this.busy.set(true);
    try {
      await this.svc.saveTemplate(this.payload(), this.editingId() ?? undefined);
      this.notify.success('Template saved.');
      this.editing.set(false);
      await this.load();
    } catch (err) {
      const fe = err instanceof ApiError ? Object.values(err.fieldErrors())[0] : '';
      this.formError.set(fe ? fe.replace(/^Value error, /, '') : err instanceof ApiError ? err.message : 'Save failed.');
    } finally {
      this.busy.set(false);
    }
  }

  async remove(t: MessageTemplate): Promise<void> {
    const r = await this.confirm.ask({ title: 'Delete template?', message: `“${t.name}” will be removed. Campaigns already sent keep their content.`, confirmLabel: 'Delete', danger: true });
    if (!r.confirmed) return;
    try {
      await this.svc.deleteTemplate(t.id);
      this.notify.success('Template deleted.');
      if (this.editingId() === t.id) this.cancel();
      await this.load();
    } catch (err) {
      this.notify.error(err);
    }
  }
}
