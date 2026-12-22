import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { environment } from '../../../environments/environment';
import { ApiError, ApiErrorBody, ListParams } from '../models/api.models';

/**
 * Typed access to the admin API. Every call resolves to data or rejects with ApiError
 * (status, code, safe message, requestId). Auth headers are added by authInterceptor.
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  readonly base = environment.apiBase;

  get<T>(path: string, params?: ListParams): Promise<T> {
    return this.run(this.http.get<T>(this.url(path), { params: toParams(params) }));
  }

  post<T>(path: string, body: unknown = {}): Promise<T> {
    return this.run(this.http.post<T>(this.url(path), body));
  }

  put<T>(path: string, body: unknown): Promise<T> {
    return this.run(this.http.put<T>(this.url(path), body));
  }

  patch<T>(path: string, body: unknown): Promise<T> {
    return this.run(this.http.patch<T>(this.url(path), body));
  }

  delete<T = { ok: boolean }>(path: string): Promise<T> {
    return this.run(this.http.delete<T>(this.url(path)));
  }

  /** Multipart upload (files plus string fields). */
  upload<T>(path: string, file: File | Blob, fields: Record<string, string> = {}, fileField = 'file'): Promise<T> {
    const form = new FormData();
    for (const [k, v] of Object.entries(fields)) form.append(k, v);
    form.append(fileField, file, file instanceof File ? file.name : 'upload');
    return this.run(this.http.post<T>(this.url(path), form));
  }

  /** Downloads a file response (exports, backups) as a Blob. */
  download(path: string, params?: ListParams): Promise<Blob> {
    return this.run(this.http.get(this.url(path), { params: toParams(params), responseType: 'blob' }));
  }

  url(path: string): string {
    return `${this.base}${path.startsWith('/') ? path : `/${path}`}`;
  }

  private async run<T>(obs: import('rxjs').Observable<T>): Promise<T> {
    try {
      return await firstValueFrom(obs);
    } catch (err) {
      throw toApiError(err);
    }
  }
}

export function toApiError(err: unknown): ApiError {
  if (err instanceof ApiError) return err;
  if (err instanceof HttpErrorResponse) {
    const body = (err.error && typeof err.error === 'object' ? (err.error as { error?: ApiErrorBody }).error : undefined) ?? undefined;
    if (err.status === 0) return new ApiError(0, 'network', 'Cannot reach the server. Check your connection.');
    return new ApiError(err.status, body?.code ?? 'http_error', body?.message ?? 'Something went wrong. Please try again.', body?.details, body?.requestId);
  }
  return new ApiError(0, 'unknown', err instanceof Error ? err.message : 'Something went wrong.');
}

function toParams(params?: ListParams): HttpParams | undefined {
  if (!params) return undefined;
  let p = new HttpParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== '') p = p.set(k, String(v));
  }
  return p;
}
