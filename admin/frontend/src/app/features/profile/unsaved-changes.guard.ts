import { CanDeactivateFn } from '@angular/router';

/** Pages with editable forms implement this so navigation can warn about unsaved changes. */
export interface HasUnsavedChanges {
  hasUnsavedChanges(): boolean;
}

/** Wire on a route: `canDeactivate: [unsavedChangesGuard]`. */
export const unsavedChangesGuard: CanDeactivateFn<HasUnsavedChanges> = (component) =>
  !component?.hasUnsavedChanges?.() || confirm('You have unsaved changes. Leave this page and discard them?');
