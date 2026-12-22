import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { ListParams, PageResult } from '../../core/models/api.models';
import { Asset, BulkAction, Feed } from './feeds.models';

/** Typed client for /feeds and /assets. */
@Injectable({ providedIn: 'root' })
export class FeedsApi {
  private readonly api = inject(ApiService);

  list(params: ListParams): Promise<PageResult<Feed>> {
    return this.api.get<PageResult<Feed>>('/feeds', params);
  }

  get(id: string): Promise<Feed> {
    return this.api.get<Feed>(`/feeds/${id}`);
  }

  create(body: Partial<Feed>): Promise<Feed> {
    return this.api.post<Feed>('/feeds', body);
  }

  update(id: string, body: Partial<Feed>): Promise<Feed> {
    return this.api.patch<Feed>(`/feeds/${id}`, body);
  }

  publish(id: string): Promise<Feed> {
    return this.api.post<Feed>(`/feeds/${id}/publish`);
  }

  schedule(id: string, scheduledAt: string): Promise<Feed> {
    return this.api.post<Feed>(`/feeds/${id}/schedule`, { scheduledAt });
  }

  unpublish(id: string): Promise<Feed> {
    return this.api.post<Feed>(`/feeds/${id}/unpublish`);
  }

  archive(id: string): Promise<Feed> {
    return this.api.post<Feed>(`/feeds/${id}/archive`);
  }

  remove(id: string): Promise<{ ok: boolean }> {
    return this.api.delete(`/feeds/${id}`);
  }

  bulk(ids: string[], action: BulkAction): Promise<{ done: string[]; failed: { id: string; message: string }[] }> {
    return this.api.post('/feeds/bulk', { ids, action });
  }

  preview(content: string): Promise<{ html: string }> {
    return this.api.post('/feeds/preview', { content });
  }

  upload(file: File, kind: 'feed' | 'attachment', related = ''): Promise<Asset> {
    return this.api.upload<Asset>('/assets', file, { kind, related });
  }

  assets(related: string): Promise<{ items: Asset[] }> {
    return this.api.get('/assets', { related });
  }

  deleteAsset(id: string): Promise<{ ok: boolean }> {
    return this.api.delete(`/assets/${id}`);
  }

  aiText(body: { feature: 'feed_content'; title: string; type: string; tone: string; prompt: string }): Promise<{ text: string }> {
    return this.api.post('/ai/generate/text', body);
  }

  aiImage(prompt: string): Promise<{ assetId: string; url: string }> {
    return this.api.post('/ai/generate/image', { kind: 'banner', prompt });
  }

  assetContentUrl(id: string): string {
    return this.api.url(`/assets/${id}/content`);
  }
}
