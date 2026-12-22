import { Component, computed, effect, inject, input, signal, untracked, viewChild } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormArray, FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { MatButton, MatIconButton } from '@angular/material/button';
import { MatFormField, MatLabel, MatHint, MatError, MatSuffix } from '@angular/material/form-field';
import { MatInput } from '@angular/material/input';
import { MatSelect, MatOption } from '@angular/material/select';
import { MatIcon } from '@angular/material/icon';
import { MatChipGrid, MatChipInput, MatChipInputEvent, MatChipRemove, MatChipRow } from '@angular/material/chips';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { provideNativeDateAdapter } from '@angular/material/core';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBar } from '@angular/material/progress-bar';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { MatAutocomplete, MatAutocompleteTrigger } from '@angular/material/autocomplete';
import { COMMA, ENTER } from '@angular/cdk/keycodes';
import { AuthService } from '../../core/auth/auth.service';
import { NotifyService } from '../../core/services/notify.service';
import { ApiService } from '../../core/services/api.service';
import { ApiError } from '../../core/models/api.models';
import { ConfirmService } from '../../shared/components/confirm-dialog';
import { PageHeader } from '../../shared/components/page-header';
import { StateView } from '../../shared/components/state';
import { StatusChip } from '../../shared/components/status-chip';
import { FeedsApi } from './feeds-api.service';
import { Asset, EVENT_STATUSES, FEED_TYPES, Feed, FeedType, isEventType, typeLabel } from './feeds.models';
import { RichTextEditor } from './rich-text-editor';
import { FeedPreviewDialog, PreviewData } from './preview-dialog';
import { HasUnsavedChanges } from './unsaved-changes.guard';
import { browserTimeZone, timeZones, utcToZoned, zonedToUtcIso } from './zoned-time';

const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

export function slugify(text: string): string {
  return text.normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 100);
}

@Component({
  selector: 'adm-feed-editor',
  imports: [
    DatePipe, ReactiveFormsModule, RouterLink, MatButton, MatIconButton, MatFormField, MatLabel, MatHint, MatError, MatSuffix, MatInput,
    MatSelect, MatOption, MatIcon, MatChipGrid, MatChipInput, MatChipRemove, MatChipRow, MatDatepickerModule, MatProgressBar,
    MatProgressSpinner, MatAutocomplete, MatAutocompleteTrigger, PageHeader, StateView, StatusChip, RichTextEditor,
  ],
  providers: [provideNativeDateAdapter()],
  templateUrl: './feed-editor.html',
  styleUrl: './feed-editor.scss',
  host: { '(window:beforeunload)': 'beforeUnload($event)' },
})
export class FeedEditorPage implements HasUnsavedChanges {
  private readonly api = inject(FeedsApi);
  private readonly http = inject(ApiService);
  private readonly notify = inject(NotifyService);
  private readonly confirm = inject(ConfirmService);
  private readonly dialog = inject(MatDialog);
  private readonly router = inject(Router);
  protected readonly auth = inject(AuthService);
  private readonly editor = viewChild(RichTextEditor);

  /** Route param (absent on /feeds/new). */
  readonly id = input<string>();

  protected readonly types = FEED_TYPES;
  protected readonly eventStatuses = EVENT_STATUSES;
  protected readonly zones = timeZones();
  protected readonly separators = [ENTER, COMMA] as const;
  protected readonly tones = ['Professional', 'Friendly', 'Inspiring', 'Informative', 'Playful'];

  protected readonly feed = signal<Feed | null>(null);
  protected readonly loading = signal(false);
  protected readonly loadError = signal('');
  protected readonly busy = signal(false);
  protected readonly featured = signal<{ assetId: string; url: string } | null>(null);
  protected readonly attachments = signal<Asset[]>([]);
  protected readonly uploadingImage = signal(false);
  protected readonly uploadingAttachment = signal(false);
  protected readonly aiOpen = signal(false);
  protected readonly aiBusy = signal<'' | 'text' | 'image'>('');
  protected readonly fieldErrors = signal<Record<string, string>>({});
  private slugTouched = false;
  private savedSnapshot = '';

  protected readonly isNew = computed(() => !this.id() || this.id() === 'new');
  protected readonly canEdit = computed(() => (this.isNew() ? this.auth.can('feeds.create') : this.auth.can('feeds.edit')));
  protected readonly related = computed(() => (this.feed() ? `feed:${this.feed()!.id}` : ''));

  protected readonly form = new FormGroup({
    title: new FormControl('', { nonNullable: true, validators: [Validators.required, Validators.maxLength(200)] }),
    slug: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(120), Validators.pattern(SLUG)] }),
    type: new FormControl<FeedType>('blog', { nonNullable: true }),
    shortDescription: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(500)] }),
    content: new FormControl('', { nonNullable: true }),
    tags: new FormArray<FormControl<string>>([]),
    category: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(60)] }),
    seoTitle: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(70)] }),
    seoDescription: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(170)] }),
    timezone: new FormControl(browserTimeZone(), { nonNullable: true }),
    startDate: new FormControl<Date | null>(null),
    startTime: new FormControl('10:00', { nonNullable: true }),
    endDate: new FormControl<Date | null>(null),
    endTime: new FormControl('12:00', { nonNullable: true }),
    venue: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(200)] }),
    meetingUrl: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^(https?:\/\/.+)?$/), Validators.maxLength(500)] }),
    registrationUrl: new FormControl('', { nonNullable: true, validators: [Validators.pattern(/^(https?:\/\/.+)?$/), Validators.maxLength(500)] }),
    organizer: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(120)] }),
    capacity: new FormControl<number | null>(null, { validators: [Validators.min(0)] }),
    eventStatus: new FormControl<string>('scheduled', { nonNullable: true }),
  });
  protected readonly scheduleForm = new FormGroup({
    date: new FormControl<Date | null>(null, Validators.required),
    time: new FormControl('09:00', { nonNullable: true, validators: [Validators.required] }),
  });
  protected readonly ai = new FormGroup({
    tone: new FormControl('Professional', { nonNullable: true }),
    prompt: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(1000)] }),
  });

  protected readonly type = signal<FeedType>('blog');
  protected readonly isEvent = computed(() => isEventType(this.type()));
  protected readonly tagValues = signal<string[]>([]);
  protected readonly minDate = new Date();

  constructor() {
    this.form.controls.type.valueChanges.subscribe((t) => this.type.set(t));
    this.form.controls.title.valueChanges.subscribe((t) => {
      if (!this.slugTouched && this.isNew()) this.form.controls.slug.setValue(slugify(t), { emitEvent: false });
    });
    this.form.controls.tags.valueChanges.subscribe((v) => this.tagValues.set(v));
    effect(() => {
      const id = this.id();
      untracked(() => {
        if (id && id !== 'new') void this.load(id);
        else this.markSaved();
      });
    });
    effect(() => {
      if (!this.canEdit()) this.form.disable({ emitEvent: false });
    });
  }

  hasUnsavedChanges(): boolean {
    return this.canEdit() && this.snapshot() !== this.savedSnapshot;
  }

  protected beforeUnload(e: BeforeUnloadEvent): void {
    if (this.hasUnsavedChanges()) e.preventDefault();
  }

  async load(id: string): Promise<void> {
    this.loading.set(true);
    this.loadError.set('');
    try {
      const f = await this.api.get(id);
      this.feed.set(f);
      this.patchForm(f);
      const assets = await this.api.assets(`feed:${f.id}`).catch(() => ({ items: [] as Asset[] }));
      this.attachments.set(assets.items.filter((a) => (f.attachments ?? []).includes(a.id)));
      this.markSaved();
    } catch (err) {
      this.loadError.set(err instanceof ApiError ? err.message : 'Could not load this feed.');
    } finally {
      this.loading.set(false);
    }
  }

  private patchForm(f: Feed): void {
    const tz = f.timezone || browserTimeZone();
    const start = f.startAt ? utcToZoned(f.startAt, tz) : null;
    const end = f.endAt ? utcToZoned(f.endAt, tz) : null;
    this.form.patchValue({
      title: f.title, slug: f.slug, type: f.type, shortDescription: f.shortDescription ?? '', content: f.content ?? '',
      category: f.category ?? '', seoTitle: f.seoTitle ?? '', seoDescription: f.seoDescription ?? '', timezone: tz,
      startDate: start?.date ?? null, startTime: start?.time ?? '10:00', endDate: end?.date ?? null, endTime: end?.time ?? '12:00',
      venue: f.venue ?? '', meetingUrl: f.meetingUrl ?? '', registrationUrl: f.registrationUrl ?? '', organizer: f.organizer ?? '',
      capacity: f.capacity ?? null, eventStatus: f.eventStatus ?? 'scheduled',
    });
    this.type.set(f.type);
    this.form.controls.tags.clear();
    for (const t of f.tags ?? []) this.form.controls.tags.push(new FormControl(t, { nonNullable: true }));
    this.featured.set(f.featuredImage ?? null);
    this.slugTouched = true;
    if (f.scheduledAt) {
      const s = utcToZoned(f.scheduledAt, browserTimeZone());
      this.scheduleForm.setValue({ date: s.date, time: s.time });
    }
  }

  private payload(): Partial<Feed> {
    const v = this.form.getRawValue();
    const body: Partial<Feed> = {
      title: v.title.trim(), slug: v.slug || undefined, type: v.type, shortDescription: v.shortDescription, content: v.content,
      tags: v.tags, category: v.category, seoTitle: v.seoTitle, seoDescription: v.seoDescription,
      featuredImage: this.featured(), attachments: this.attachments().map((a) => a.id),
    };
    if (isEventType(v.type)) {
      Object.assign(body, {
        timezone: v.timezone,
        startAt: v.startDate ? zonedToUtcIso(v.startDate, v.startTime, v.timezone) : null,
        endAt: v.endDate ? zonedToUtcIso(v.endDate, v.endTime, v.timezone) : null,
        venue: v.venue, meetingUrl: v.meetingUrl, registrationUrl: v.registrationUrl, organizer: v.organizer,
        capacity: v.capacity ?? null, eventStatus: v.eventStatus,
      });
    }
    return body;
  }

  private snapshot(): string {
    return JSON.stringify(this.payload());
  }

  private markSaved(): void {
    this.savedSnapshot = this.snapshot();
    this.form.markAsPristine();
  }

  protected onSlugInput(): void {
    this.slugTouched = true;
  }

  /** Saves (create or update). Returns the saved feed, or null when invalid/failed. */
  async save(quiet = false): Promise<Feed | null> {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      this.notify.info('Fix the highlighted fields first.');
      return null;
    }
    const body = this.payload();
    if (isEventType(body.type) && body.startAt && body.endAt && body.endAt < body.startAt) {
      this.notify.info("The event can't end before it starts.");
      return null;
    }
    this.busy.set(true);
    this.fieldErrors.set({});
    try {
      const f = this.isNew() ? await this.api.create(body) : await this.api.update(this.feed()!.id, body);
      this.feed.set(f);
      this.form.controls.slug.setValue(f.slug, { emitEvent: false });
      this.markSaved();
      if (!quiet) this.notify.success(this.isNew() ? 'Draft created.' : 'Saved.');
      if (this.isNew()) await this.router.navigate(['/feeds', f.id], { replaceUrl: true });
      return f;
    } catch (err) {
      if (err instanceof ApiError) this.fieldErrors.set(err.fieldErrors());
      this.notify.error(err);
      return null;
    } finally {
      this.busy.set(false);
    }
  }

  async publish(): Promise<void> {
    const ok = await this.confirm.ask({ title: 'Publish now?', message: 'It will be visible on the website and in the app right away.', confirmLabel: 'Publish' });
    if (!ok.confirmed) return;
    await this.transition(async (id) => this.api.publish(id), 'Published.');
  }

  async schedule(): Promise<void> {
    const v = this.scheduleForm.getRawValue();
    if (!v.date || this.scheduleForm.invalid) {
      this.scheduleForm.markAllAsTouched();
      return;
    }
    const iso = zonedToUtcIso(v.date, v.time, browserTimeZone());
    if (new Date(iso) <= new Date()) {
      this.notify.info('Pick a time in the future.');
      return;
    }
    await this.transition(async (id) => this.api.schedule(id, iso), 'Scheduled.');
  }

  async unpublish(): Promise<void> {
    const ok = await this.confirm.ask({ title: 'Unpublish?', message: 'Readers will no longer see it.', confirmLabel: 'Unpublish' });
    if (ok.confirmed) await this.transition(async (id) => this.api.unpublish(id), 'Unpublished.');
  }

  async archive(): Promise<void> {
    const ok = await this.confirm.ask({ title: 'Archive?', message: 'Archived items are hidden from readers and kept for reference.', confirmLabel: 'Archive' });
    if (ok.confirmed) await this.transition(async (id) => this.api.archive(id), 'Archived.');
  }

  async remove(): Promise<void> {
    const f = this.feed();
    if (!f) return;
    const ok = await this.confirm.ask({ title: 'Delete this feed?', message: `“${f.title}” and its uploaded files will be permanently deleted.`, confirmLabel: 'Delete', danger: true, typeToConfirm: 'DELETE' });
    if (!ok.confirmed) return;
    try {
      await this.api.remove(f.id);
      this.markSaved();
      this.savedSnapshot = this.snapshot();
      this.notify.success('Deleted.');
      await this.router.navigateByUrl('/feeds');
    } catch (err) {
      this.notify.error(err);
    }
  }

  private async transition(fn: (id: string) => Promise<Feed>, message: string): Promise<void> {
    const saved = this.hasUnsavedChanges() || this.isNew() ? await this.save(true) : this.feed();
    if (!saved) return;
    this.busy.set(true);
    try {
      this.feed.set(await fn(saved.id));
      this.notify.success(message);
    } catch (err) {
      this.notify.error(err);
    } finally {
      this.busy.set(false);
    }
  }

  async preview(): Promise<void> {
    const v = this.form.getRawValue();
    let html = v.content;
    try {
      html = (await this.api.preview(v.content)).html;
    } catch {
      /* fall back to client-side sanitizing only */
    }
    const p = this.payload();
    const data: PreviewData = {
      title: v.title, shortDescription: v.shortDescription, html, imageUrl: this.featured()?.url ?? '', typeLabel: typeLabel(v.type),
      author: this.feed()?.authorName || this.auth.me()?.displayName || '', tags: v.tags, startAt: isEventType(v.type) ? p.startAt : null, venue: v.venue,
    };
    this.dialog.open(FeedPreviewDialog, { data, width: '820px', maxWidth: 'calc(100vw - 24px)', maxHeight: '90vh' });
  }

  // ---- tags ----
  protected addTag(e: MatChipInputEvent): void {
    const value = (e.value || '').trim();
    const tags = this.form.controls.tags;
    if (value && value.length <= 40 && tags.length < 20 && !tags.value.some((t) => t.toLowerCase() === value.toLowerCase())) {
      tags.push(new FormControl(value, { nonNullable: true }));
      tags.markAsDirty();
    }
    e.chipInput.clear();
  }

  protected removeTag(i: number): void {
    this.form.controls.tags.removeAt(i);
    this.form.controls.tags.markAsDirty();
  }

  // ---- images & attachments ----
  async onFeatured(e: Event): Promise<void> {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) {
      this.notify.info('Images must be under 10 MB.');
      return;
    }
    this.uploadingImage.set(true);
    try {
      const a = await this.api.upload(file, 'feed', this.related());
      this.featured.set({ assetId: a.id, url: a.url });
    } catch (err) {
      this.notify.error(err, 'Upload failed.');
    } finally {
      this.uploadingImage.set(false);
    }
  }

  protected clearFeatured(): void {
    this.featured.set(null);
  }

  async onAttachment(e: Event): Promise<void> {
    const input = e.target as HTMLInputElement;
    const files = [...(input.files ?? [])];
    input.value = '';
    if (this.attachments().length + files.length > 20) {
      this.notify.info('Up to 20 attachments.');
      return;
    }
    this.uploadingAttachment.set(true);
    try {
      for (const file of files) {
        const a = await this.api.upload(file, 'attachment', this.related());
        this.attachments.update((list) => [...list, a]);
      }
    } catch (err) {
      this.notify.error(err, 'Upload failed.');
    } finally {
      this.uploadingAttachment.set(false);
    }
  }

  async openAttachment(a: Asset): Promise<void> {
    try {
      const blob = await this.http.download(`/assets/${a.id}/content`);
      const url = URL.createObjectURL(blob);
      window.open(url, '_blank', 'noopener');
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      this.notify.error(err);
    }
  }

  async removeAttachment(a: Asset): Promise<void> {
    this.attachments.update((list) => list.filter((x) => x.id !== a.id));
    // Only delete files that aren't saved on the feed yet; saved ones go when the feed is saved without them.
    if (!(this.feed()?.attachments ?? []).includes(a.id)) await this.api.deleteAsset(a.id).catch(() => undefined);
  }

  // ---- AI assist ----
  async generateText(): Promise<void> {
    const v = this.form.getRawValue();
    if (!v.title.trim() && !this.ai.value.prompt?.trim()) {
      this.notify.info('Add a title or describe what to write first.');
      return;
    }
    if (v.content.trim()) {
      const ok = await this.confirm.ask({ title: 'Replace the content?', message: 'The AI draft will replace what is in the editor now.', confirmLabel: 'Replace' });
      if (!ok.confirmed) return;
    }
    this.aiBusy.set('text');
    try {
      const res = await this.api.aiText({ feature: 'feed_content', title: v.title, type: v.type, tone: this.ai.value.tone ?? 'Professional', prompt: this.ai.value.prompt ?? '' });
      this.editor()?.setHtml(res.text);
      this.notify.success('Draft generated. Review it before publishing.');
    } catch (err) {
      this.aiError(err);
    } finally {
      this.aiBusy.set('');
    }
  }

  async generateBanner(): Promise<void> {
    const v = this.form.getRawValue();
    const prompt = [v.title, v.shortDescription, this.ai.value.prompt].filter((x) => x?.trim()).join('. ');
    if (!prompt) {
      this.notify.info('Add a title first.');
      return;
    }
    this.aiBusy.set('image');
    try {
      const res = await this.api.aiImage(prompt);
      this.featured.set({ assetId: res.assetId, url: res.url });
      this.notify.success('Banner generated.');
    } catch (err) {
      this.aiError(err);
    } finally {
      this.aiBusy.set('');
    }
  }

  private aiError(err: unknown): void {
    if (err instanceof ApiError && (err.code === 'not_configured' || err.status === 409)) {
      this.notify.info('Set up an AI model in Settings → AI Model.');
    } else if (err instanceof ApiError && err.status === 404) {
      this.notify.info('AI generation is not available on this server yet.');
    } else {
      this.notify.error(err);
    }
  }

  protected count(name: 'seoTitle' | 'seoDescription' | 'shortDescription'): number {
    return this.form.controls[name].value.length;
  }
}
