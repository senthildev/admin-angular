import { Injectable, inject } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ApiError } from '../models/api.models';

@Injectable({ providedIn: 'root' })
export class NotifyService {
  private readonly snack = inject(MatSnackBar);

  success(message: string): void {
    this.snack.open(message, 'OK', { duration: 3500, panelClass: 'adm-snack-success' });
  }

  error(err: unknown, fallback = 'Something went wrong.'): void {
    const message = err instanceof ApiError ? err.message : err instanceof Error ? err.message : fallback;
    const ref = err instanceof ApiError && err.requestId ? ` (ref ${err.requestId})` : '';
    this.snack.open(message + ref, 'Dismiss', { duration: 6000, panelClass: 'adm-snack-error' });
  }

  info(message: string): void {
    this.snack.open(message, undefined, { duration: 3000 });
  }
}
