import { Component, computed, inject, signal } from '@angular/core';
import { MAT_DIALOG_DATA, MatDialogActions, MatDialogClose, MatDialogContent, MatDialogRef, MatDialogTitle } from '@angular/material/dialog';
import { MatButton } from '@angular/material/button';
import { MatCheckbox } from '@angular/material/checkbox';
import { MatRadioButton, MatRadioGroup } from '@angular/material/radio';
import { BackupItem } from './backup.models';

/** Choose the backup scope and which configuration items to include. */
@Component({
  selector: 'adm-create-backup-dialog',
  imports: [MatDialogTitle, MatDialogContent, MatDialogActions, MatDialogClose, MatButton, MatCheckbox, MatRadioGroup, MatRadioButton],
  template: `
    <h2 mat-dialog-title>Create backup</h2>
    <mat-dialog-content>
      <mat-radio-group class="scope" [value]="scope()" (change)="setScope($event.value)" aria-label="Backup scope">
        <mat-radio-button value="configuration">Configuration</mat-radio-button>
        <mat-radio-button value="application">Configuration + application data</mat-radio-button>
      </mat-radio-group>
      <div class="items">
        @for (i of visible(); track i.id) {
          <mat-checkbox [checked]="selected().has(i.id)" (change)="toggle(i.id, $event.checked)">{{ i.label }}</mat-checkbox>
        }
      </div>
      <p class="note">Backups are encrypted with this server's key. Passwords, codes, sessions, access tokens and provider secrets are never included.</p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>Cancel</button>
      <button mat-flat-button type="button" [disabled]="!selected().size" (click)="create()">Create backup</button>
    </mat-dialog-actions>
  `,
  styles: `.scope { display: grid; gap: 4px; margin-bottom: 12px; } .items { display: grid; gap: 2px; }
    .note { color: var(--adm-text-muted); font-size: 12.5px; margin: 12px 0 0; }`,
})
export class CreateBackupDialog {
  private readonly items = inject<BackupItem[]>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<CreateBackupDialog>);
  protected readonly scope = signal<'configuration' | 'application'>('configuration');
  protected readonly visible = computed(() => this.items.filter((i) => this.scope() === 'application' || i.scope === 'configuration'));
  protected readonly selected = signal(new Set(this.items.filter((i) => i.scope === 'configuration').map((i) => i.id)));

  protected setScope(scope: 'configuration' | 'application'): void {
    this.scope.set(scope);
    if (scope === 'configuration') this.selected.update((s) => new Set([...s].filter((id) => this.items.find((i) => i.id === id)?.scope === 'configuration')));
  }

  protected toggle(id: string, on: boolean): void {
    this.selected.update((s) => {
      const next = new Set(s);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  protected create(): void {
    this.ref.close({ scope: this.scope(), include: [...this.selected()] });
  }
}
