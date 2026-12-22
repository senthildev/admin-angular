import { Injectable, inject } from '@angular/core';
import { ApiService } from '../../core/services/api.service';
import { PageResult } from '../../core/models/api.models';
import {
  Audience, Campaign, ChannelConfig, ChannelMessage, ChannelTestResult, ChannelType, ChannelsResponse, Delivery, Estimate,
  MessageTemplate, Recipient, RenderedPreview,
} from './channels.models';

export interface ChannelConfigInput {
  provider: string;
  enabled: boolean;
  fields: Record<string, string | number>;
  secrets: Record<string, string>;
  costPerMessage: number;
  ratePerSecond: number;
}

export interface CampaignInput {
  title: string;
  channels: ChannelType[];
  audience: Audience;
  messages: Partial<Record<ChannelType, ChannelMessage>>;
  scheduledAt?: string | null;
}

@Injectable({ providedIn: 'root' })
export class ChannelsService {
  private readonly api = inject(ApiService);

  list(): Promise<ChannelsResponse> {
    return this.api.get('/channels');
  }
  save(channel: ChannelType, body: ChannelConfigInput): Promise<ChannelConfig> {
    return this.api.put(`/channels/${channel}`, body);
  }
  test(channel: ChannelType, action: 'connection' | 'send', to = ''): Promise<ChannelTestResult> {
    return this.api.post(`/channels/${channel}/test`, { action, to });
  }

  templates(channel = ''): Promise<PageResult<MessageTemplate>> {
    return this.api.get('/channels/templates/list', { channel, page_size: 100 });
  }
  saveTemplate(t: Omit<MessageTemplate, 'id' | 'updatedAt'>, id?: string): Promise<MessageTemplate> {
    return id ? this.api.put(`/channels/templates/${id}`, t) : this.api.post('/channels/templates', t);
  }
  deleteTemplate(id: string): Promise<unknown> {
    return this.api.delete(`/channels/templates/${id}`);
  }

  estimate(channels: ChannelType[], audience: Audience): Promise<Estimate> {
    return this.api.post('/messages/estimate', { channels, audience });
  }
  recipients(search: string, role = ''): Promise<{ items: Recipient[] }> {
    return this.api.get('/messages/recipients', { search, role });
  }
  preview(channels: ChannelType[], messages: Partial<Record<ChannelType, ChannelMessage>>): Promise<Partial<Record<ChannelType, RenderedPreview>>> {
    return this.api.post('/messages/preview', { channels, messages });
  }
  testSend(channels: ChannelType[], messages: Partial<Record<ChannelType, ChannelMessage>>): Promise<{ results: { channel: ChannelType; ok: boolean; to?: string; error?: string }[] }> {
    return this.api.post('/messages/test', { channels, messages });
  }
  createCampaign(body: CampaignInput): Promise<Campaign> {
    return this.api.post('/messages', body);
  }
  history(params: { page: number; page_size: number; status?: string; channel?: string; search?: string }): Promise<PageResult<Campaign>> {
    return this.api.get('/messages', params);
  }
  campaign(id: string): Promise<Campaign> {
    return this.api.get(`/messages/${id}`);
  }
  deliveries(id: string, params: { page: number; page_size: number; status?: string; channel?: string }): Promise<PageResult<Delivery>> {
    return this.api.get(`/messages/${id}/deliveries`, params);
  }
  cancel(id: string): Promise<Campaign> {
    return this.api.post(`/messages/${id}/cancel`);
  }
}
