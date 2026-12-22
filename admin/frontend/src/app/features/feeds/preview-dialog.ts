import { Component, inject } from '@angular/core';
import { DatePipe } from '@angular/common';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { cleanHtml } from './rich-text-editor';

export interface PreviewData {
  title: string;
  shortDescription: string;
  html: string;
  imageUrl: string;
  typeLabel: string;
  author: string;
  tags: string[];
  startAt?: string | null;
  venue?: string;
}

/** Read-only preview of a feed as readers will see it (HTML sanitized by the server and again here). */
@Component({
  selector: 'adm-feed-preview-dialog',
  imports: [DatePipe, MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatIcon],
  template: `
    <h2 mat-dialog-title>Preview</h2>
    <mat-dialog-content>
      <article class="preview">
        @if (data.imageUrl) { <img class="hero" [src]="data.imageUrl" alt="" /> }
        <p class="kicker">{{ data.typeLabel }} · {{ data.author }}</p>
        <h1>{{ data.title || 'Untitled' }}</h1>
        @if (data.startAt) {
          <p class="event"><mat-icon>event</mat-icon>{{ data.startAt | date: 'EEEE d MMMM y, h:mm a' }}@if (data.venue) { · {{ data.venue }} }</p>
        }
        @if (data.shortDescription) { <p class="lead">{{ data.shortDescription }}</p> }
        <div class="body" [innerHTML]="html"></div>
        @if (data.tags.length) {
          <p class="tags">@for (t of data.tags; track t) { <span>#{{ t }}</span> }</p>
        }
      </article>
    </mat-dialog-content>
    <mat-dialog-actions align="end"><button mat-flat-button mat-dialog-close>Close</button></mat-dialog-actions>
  `,
  styles: `
    .preview { max-width: 720px; margin: 0 auto; }
    .hero { width: 100%; max-height: 320px; object-fit: cover; border-radius: var(--adm-radius-lg); margin-bottom: 16px; }
    .kicker { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--adm-primary-strong); }
    h1 { margin: 6px 0 10px; font-size: 26px; }
    .lead { font-size: 16px; color: var(--adm-text-muted); }
    .event { display: flex; gap: 6px; align-items: center; color: var(--adm-text-muted); }
    .body { line-height: 1.7; }
    .body ::ng-deep img { max-width: 100%; height: auto; border-radius: 8px; }
    .body ::ng-deep blockquote { border-left: 3px solid var(--adm-primary); margin: 12px 0; padding: 2px 14px; color: var(--adm-text-muted); }
    .tags { display: flex; flex-wrap: wrap; gap: 8px; color: var(--adm-primary-strong); font-weight: 600; }
  `,
})
export class FeedPreviewDialog {
  protected readonly data = inject<PreviewData>(MAT_DIALOG_DATA);
  protected readonly html = cleanHtml(this.data.html);
}
