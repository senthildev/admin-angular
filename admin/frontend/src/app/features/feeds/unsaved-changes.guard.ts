import { CanDeactivateFn } from '@angular/router';
import { inject } from '@angular/core';
import { ConfirmService } from '../../shared/components/confirm-dialog';

export interface HasUnsavedChanges {
  hasUnsavedChanges(): boolean;
}

/** Asks before leaving a page with unsaved edits. */
export const unsavedChangesGuard: CanDeactivateFn<HasUnsavedChanges> = async (component) => {
  if (!component?.hasUnsavedChanges()) return true;
  const confirm = inject(ConfirmService);
  const res = await confirm.ask({ title: 'Discard unsaved changes?', message: 'You have changes that have not been saved.', confirmLabel: 'Discard', danger: true });
  return res.confirmed;
};
