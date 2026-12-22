export type ChannelType = 'email' | 'sms' | 'whatsapp' | 'voice';
export const CHANNEL_TYPES: ChannelType[] = ['email', 'sms', 'whatsapp', 'voice'];

export interface ChannelTestResult {
  ok: boolean;
  detail: string;
  code?: string;
  at?: string;
}

export interface ChannelConfig {
  channel: ChannelType;
  provider: string;
  enabled: boolean;
  configured: boolean;
  fields: Record<string, string | number>;
  /** Masked hints only ("••••1234"); secret values are never sent to the browser. */
  secrets: Record<string, string>;
  costPerMessage: number;
  ratePerSecond: number;
  lastTest?: ChannelTestResult | null;
  callbackUrl?: string;
  verifyToken?: string;
  updatedAt?: string;
}

export interface ProviderSpec {
  fields: string[];
  secrets: string[];
  required: string[];
  requiredSecrets: string[];
}

export interface ChannelsResponse {
  items: ChannelConfig[];
  providers: Record<ChannelType, Record<string, ProviderSpec>>;
  variables: string[];
}

export interface WhatsAppBinding {
  name: string;
  language: string;
  params: string[];
}

export interface MessageTemplate {
  id: string;
  channel: ChannelType;
  name: string;
  subject: string;
  body: string;
  dltTemplateId: string;
  whatsapp: WhatsAppBinding | null;
  updatedAt?: string;
}

export interface ChannelMessage {
  templateId?: string;
  subject?: string;
  body?: string;
  dltTemplateId?: string;
  whatsapp?: WhatsAppBinding | null;
}

export interface Audience {
  mode: 'all' | 'filtered' | 'specific';
  role?: string;
  search?: string;
  uids?: string[];
}

export interface Estimate {
  audienceSize: number;
  estimatedCost: number;
  sample: Record<string, string> | null;
  channels: {
    channel: ChannelType;
    recipients: number;
    excluded: { inactive: number; noAddress: number; optedOut: number };
    estimatedCost: number;
    configured: boolean;
    enabled: boolean;
  }[];
}

export interface Recipient {
  uid: string;
  name: string;
  email: string;
  phone: string;
  role: string;
}

export type CampaignStatus = 'queued' | 'scheduled' | 'sending' | 'completed' | 'failed' | 'cancelled';

export interface Campaign {
  id: string;
  title: string;
  channels: ChannelType[];
  audience: Audience;
  status: CampaignStatus;
  createdBy: string;
  createdByEmail: string;
  scheduledAt: string | null;
  createdAt: string;
  completedAt?: string;
  recipientCount: number;
  estimatedCost: number;
  counts: { queued: number; sent: number; delivered: number; failed: number };
  messages?: Record<ChannelType, ChannelMessage>;
}

export interface Delivery {
  id: string;
  channel: ChannelType;
  uid: string;
  to: string;
  status: 'queued' | 'sending' | 'sent' | 'delivered' | 'failed';
  attempts: number;
  providerMessageId: string;
  error: string;
  createdAt: string;
  sentAt?: string;
}

export interface RenderedPreview {
  subject?: string;
  html?: string;
  text?: string;
  template?: string;
  language?: string;
  params?: string[];
}
