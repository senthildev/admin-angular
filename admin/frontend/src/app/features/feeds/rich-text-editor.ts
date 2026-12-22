import { Component, ElementRef, forwardRef, inject, input, signal, viewChild } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';
import { MatIcon } from '@angular/material/icon';
import { MatIconButton } from '@angular/material/button';
import { MatTooltip } from '@angular/material/tooltip';
import { MatDivider } from '@angular/material/divider';
import DOMPurify, { type Config } from 'dompurify';
import { NotifyService } from '../../core/services/notify.service';
import { FeedsApi } from './feeds-api.service';

interface ToolbarButton {
  icon: string;
  label: string;
  run: () => void;
  active?: () => boolean;
}

/** Tags and attributes the editor keeps (mirrors the server's nh3 allow-list). */
export const EDITOR_PURIFY: Config = {
  ALLOWED_TAGS: ['p', 'h2', 'h3', 'h4', 'strong', 'b', 'em', 'i', 'u', 's', 'a', 'ul', 'ol', 'li', 'blockquote', 'code', 'pre', 'img', 'figure', 'figcaption', 'hr', 'br', 'table', 'thead', 'tbody', 'tr', 'th', 'td'],
  ALLOWED_ATTR: ['href', 'title', 'src', 'alt', 'width', 'height', 'data-asset-id', 'colspan', 'rowspan'],
  ALLOWED_URI_REGEXP: /^(?:https?:|mailto:)/i,
};

export function cleanHtml(html: string): string {
  return String(DOMPurify.sanitize(html ?? '', { ...EDITOR_PURIFY, RETURN_TRUSTED_TYPE: false }));
}

/**
 * Small accessible rich-text editor (contenteditable + toolbar). Emits sanitized HTML; the
 * server sanitizes again on save. Images upload through /assets and carry data-asset-id so
 * the backend can link them to the feed.
 */
@Component({
  selector: 'adm-rich-text-editor',
  imports: [MatIcon, MatIconButton, MatTooltip, MatDivider],
  providers: [{ provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => RichTextEditor), multi: true }],
  template: `
    <div class="rte" [class.is-focused]="focused()" [class.is-disabled]="disabled()">
      <div class="rte__toolbar" role="toolbar" [attr.aria-label]="label() + ' formatting'" (mousedown)="$event.preventDefault()">
        @for (group of groups; track $index; let last = $last) {
          @for (b of group; track b.label) {
            <button mat-icon-button type="button" [matTooltip]="b.label" [attr.aria-label]="b.label" [attr.aria-pressed]="b.active ? b.active() : null"
              [class.is-active]="b.active?.()" [disabled]="disabled() || uploading()" (click)="b.run()">
              <mat-icon>{{ b.icon }}</mat-icon>
            </button>
          }
          @if (!last) { <mat-divider vertical /> }
        }
        <input #imageInput type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden (change)="onImage($event)" />
        @if (uploading()) { <span class="rte__status" role="status">Uploading image…</span> }
      </div>
      <div #editable class="rte__area" contenteditable="true" role="textbox" aria-multiline="true" [attr.aria-label]="label()"
        [attr.contenteditable]="!disabled()" (input)="onInput()" (focus)="focused.set(true)" (blur)="onBlur()"
        (keyup)="refreshState()" (mouseup)="refreshState()" (paste)="onPaste($event)" [attr.data-placeholder]="placeholder()"></div>
    </div>
  `,
  styleUrl: './rich-text-editor.scss',
})
export class RichTextEditor implements ControlValueAccessor {
  private readonly api = inject(FeedsApi);
  private readonly notify = inject(NotifyService);
  private readonly editable = viewChild.required<ElementRef<HTMLDivElement>>('editable');
  private readonly imageInput = viewChild.required<ElementRef<HTMLInputElement>>('imageInput');

  readonly label = input('Content');
  readonly placeholder = input('Write something…');
  /** `related` passed to /assets for uploaded images (e.g. "feed:<id>"). */
  readonly related = input('');

  protected readonly focused = signal(false);
  protected readonly disabled = signal(false);
  protected readonly uploading = signal(false);
  private readonly state = signal<Record<string, boolean>>({});
  private onChange: (v: string) => void = () => undefined;
  private onTouched: () => void = () => undefined;
  private savedRange: Range | null = null;

  protected readonly groups: ToolbarButton[][] = [
    [
      { icon: 'format_bold', label: 'Bold', run: () => this.exec('bold'), active: () => !!this.state()['bold'] },
      { icon: 'format_italic', label: 'Italic', run: () => this.exec('italic'), active: () => !!this.state()['italic'] },
      { icon: 'format_underlined', label: 'Underline', run: () => this.exec('underline'), active: () => !!this.state()['underline'] },
    ],
    [
      { icon: 'format_h2', label: 'Heading 2', run: () => this.block('h2') },
      { icon: 'format_h3', label: 'Heading 3', run: () => this.block('h3') },
      { icon: 'format_paragraph', label: 'Paragraph', run: () => this.block('p') },
    ],
    [
      { icon: 'format_list_bulleted', label: 'Bulleted list', run: () => this.exec('insertUnorderedList'), active: () => !!this.state()['insertUnorderedList'] },
      { icon: 'format_list_numbered', label: 'Numbered list', run: () => this.exec('insertOrderedList'), active: () => !!this.state()['insertOrderedList'] },
      { icon: 'format_quote', label: 'Quote', run: () => this.block('blockquote') },
    ],
    [
      { icon: 'link', label: 'Insert link', run: () => this.link() },
      { icon: 'image', label: 'Insert image', run: () => this.pickImage() },
      { icon: 'format_clear', label: 'Clear formatting', run: () => this.clear() },
    ],
  ];

  writeValue(value: string | null): void {
    const html = cleanHtml(value ?? '');
    const el = this.editable().nativeElement;
    if (el.innerHTML !== html) el.innerHTML = html;
  }

  registerOnChange(fn: (v: string) => void): void {
    this.onChange = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.onTouched = fn;
  }

  setDisabledState(disabled: boolean): void {
    this.disabled.set(disabled);
  }

  /** Inserts HTML (e.g. AI-generated content) replacing the current content. */
  setHtml(html: string): void {
    this.writeValue(html);
    this.emit();
  }

  protected onInput(): void {
    this.emit();
    this.refreshState();
  }

  protected onBlur(): void {
    this.focused.set(false);
    this.saveSelection();
    this.onTouched();
  }

  protected onPaste(e: ClipboardEvent): void {
    const html = e.clipboardData?.getData('text/html');
    const text = e.clipboardData?.getData('text/plain') ?? '';
    e.preventDefault();
    if (html) document.execCommand('insertHTML', false, cleanHtml(html));
    else document.execCommand('insertText', false, text);
    this.emit();
  }

  protected refreshState(): void {
    const s: Record<string, boolean> = {};
    for (const cmd of ['bold', 'italic', 'underline', 'insertUnorderedList', 'insertOrderedList']) {
      try {
        s[cmd] = document.queryCommandState(cmd);
      } catch {
        s[cmd] = false;
      }
    }
    this.state.set(s);
  }

  private focusEditor(): void {
    const el = this.editable().nativeElement;
    el.focus();
    if (this.savedRange) {
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(this.savedRange);
    }
  }

  private saveSelection(): void {
    const sel = window.getSelection();
    if (sel && sel.rangeCount && this.editable().nativeElement.contains(sel.anchorNode)) this.savedRange = sel.getRangeAt(0).cloneRange();
  }

  private exec(command: string, value?: string): void {
    this.focusEditor();
    document.execCommand(command, false, value);
    this.emit();
    this.refreshState();
  }

  private block(tag: 'h2' | 'h3' | 'p' | 'blockquote'): void {
    this.exec('formatBlock', `<${tag}>`);
  }

  private link(): void {
    this.saveSelection();
    const url = window.prompt('Link URL (https://…)', 'https://');
    if (!url) return;
    if (!/^(https?:|mailto:)/i.test(url)) {
      this.notify.info('Links must start with https://, http:// or mailto:');
      return;
    }
    this.exec('createLink', url);
  }

  private clear(): void {
    this.exec('removeFormat');
    this.exec('formatBlock', '<p>');
  }

  private pickImage(): void {
    this.saveSelection();
    this.imageInput().nativeElement.click();
  }

  protected async onImage(e: Event): Promise<void> {
    const input = e.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    this.uploading.set(true);
    try {
      const asset = await this.api.upload(file, 'feed', this.related());
      const alt = (window.prompt('Describe the image for screen readers (alt text)', '') ?? '').replace(/"/g, '&quot;');
      this.focusEditor();
      document.execCommand('insertHTML', false, `<img src="${asset.url}" alt="${alt}" data-asset-id="${asset.id}">`);
      this.emit();
    } catch (err) {
      this.notify.error(err, 'Image upload failed.');
    } finally {
      this.uploading.set(false);
    }
  }

  private emit(): void {
    const html = cleanHtml(this.editable().nativeElement.innerHTML);
    this.onChange(html === '<br>' ? '' : html);
  }
}
