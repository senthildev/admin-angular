import { ChannelType } from './channels.models';

export interface FieldDef {
  key: string;
  label: string;
  type?: 'text' | 'number' | 'email' | 'select' | 'tel';
  options?: { value: string; label: string }[];
  hint?: string;
  placeholder?: string;
  mono?: boolean;
}

export const CHANNEL_META: Record<ChannelType, { label: string; icon: string; blurb: string }> = {
  email: { label: 'Email', icon: 'mail', blurb: 'Send through any SMTP service (Google Workspace, Amazon SES, SendGrid, Zoho…).' },
  sms: { label: 'SMS', icon: 'sms', blurb: 'MSG91 (India, DLT-registered templates) or Twilio.' },
  whatsapp: { label: 'WhatsApp', icon: 'chat', blurb: 'Meta WhatsApp Cloud API. Business-initiated messages use approved templates.' },
  voice: { label: 'Voice', icon: 'call', blurb: 'Automated calls that read your message aloud (Twilio Voice).' },
};

export const PROVIDER_LABELS: Record<string, string> = { smtp: 'SMTP', msg91: 'MSG91', twilio: 'Twilio', meta: 'Meta WhatsApp Cloud API' };

export const FIELD_DEFS: Record<string, FieldDef> = {
  host: { key: 'host', label: 'SMTP host', placeholder: 'smtp.example.com', mono: true },
  port: { key: 'port', label: 'Port', type: 'number', hint: '587 for STARTTLS, 465 for SSL' },
  username: { key: 'username', label: 'Username' },
  encryption: {
    key: 'encryption', label: 'Encryption', type: 'select',
    options: [{ value: 'starttls', label: 'STARTTLS' }, { value: 'ssl', label: 'SSL/TLS' }, { value: 'none', label: 'None' }],
  },
  senderName: { key: 'senderName', label: 'Sender name' },
  senderEmail: { key: 'senderEmail', label: 'Sender email', type: 'email' },
  replyTo: { key: 'replyTo', label: 'Reply-to address', type: 'email' },
  senderId: { key: 'senderId', label: 'Sender ID', hint: 'Your 6-character DLT header, e.g. ARNYSC', mono: true },
  defaultTemplateId: { key: 'defaultTemplateId', label: 'Default Flow / template ID', hint: 'Used when a message has no DLT template of its own', mono: true },
  dltEntityId: { key: 'dltEntityId', label: 'DLT entity ID', mono: true },
  accountSid: { key: 'accountSid', label: 'Account SID', placeholder: 'AC…', mono: true },
  fromNumber: { key: 'fromNumber', label: 'From number', type: 'tel', placeholder: '+15005550006', mono: true },
  messagingServiceSid: { key: 'messagingServiceSid', label: 'Messaging service SID (optional)', mono: true },
  phoneNumberId: { key: 'phoneNumberId', label: 'Phone number ID', mono: true },
  businessAccountId: { key: 'businessAccountId', label: 'WhatsApp Business account ID', mono: true },
  apiVersion: { key: 'apiVersion', label: 'Graph API version', placeholder: 'v21.0', mono: true },
  defaultLanguage: { key: 'defaultLanguage', label: 'Default template language', placeholder: 'en', hint: 'e.g. en, en_US, hi' },
  callerId: { key: 'callerId', label: 'Caller ID', type: 'tel', placeholder: '+15005550006', mono: true },
  language: { key: 'language', label: 'Voice language', placeholder: 'en-IN' },
  voice: { key: 'voice', label: 'Text-to-speech voice', placeholder: 'alice or Polly.Aditi' },
};

export const SECRET_LABELS: Record<string, string> = {
  password: 'SMTP password', authKey: 'MSG91 auth key', authToken: 'Twilio auth token',
  accessToken: 'Permanent access token', appSecret: 'App secret (verifies callbacks)',
};

export function fieldDef(key: string): FieldDef {
  return FIELD_DEFS[key] ?? { key, label: key };
}
