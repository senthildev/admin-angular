export type FeedType = 'blog' | 'event' | 'event_report' | 'tech_news' | 'announcement' | 'article';
export type FeedStatus = 'draft' | 'scheduled' | 'published' | 'unpublished' | 'archived';
export type EventStatus = 'scheduled' | 'live' | 'completed' | 'postponed' | 'cancelled';

export const FEED_TYPES: { value: FeedType; label: string; icon: string }[] = [
  { value: 'blog', label: 'Blog', icon: 'article' },
  { value: 'event', label: 'Event', icon: 'event' },
  { value: 'event_report', label: 'Event report', icon: 'summarize' },
  { value: 'tech_news', label: 'Technology news', icon: 'memory' },
  { value: 'announcement', label: 'Announcement', icon: 'campaign' },
  { value: 'article', label: 'General article', icon: 'description' },
];

export const FEED_STATUSES: FeedStatus[] = ['draft', 'scheduled', 'published', 'unpublished', 'archived'];
export const EVENT_STATUSES: EventStatus[] = ['scheduled', 'live', 'completed', 'postponed', 'cancelled'];

export const typeLabel = (t: string) => FEED_TYPES.find((x) => x.value === t)?.label ?? t;
export const isEventType = (t: string | null | undefined) => t === 'event' || t === 'event_report';

export interface ImageRef {
  assetId: string;
  url: string;
}

export interface Feed {
  id: string;
  title: string;
  slug: string;
  type: FeedType;
  shortDescription: string;
  content: string;
  featuredImage: ImageRef | null;
  attachments: string[];
  tags: string[];
  category: string;
  seoTitle: string;
  seoDescription: string;
  status: FeedStatus;
  scheduledAt: string | null;
  publishedAt: string | null;
  authorUid: string;
  authorName: string;
  createdAt: string;
  updatedAt: string;
  startAt?: string | null;
  endAt?: string | null;
  timezone?: string;
  venue?: string;
  meetingUrl?: string;
  registrationUrl?: string;
  organizer?: string;
  capacity?: number | null;
  eventStatus?: EventStatus | null;
}

export interface Asset {
  id: string;
  kind: string;
  mimeType: string;
  size: number;
  originalName: string;
  public: boolean;
  url: string;
  related: string;
}

export type BulkAction = 'publish' | 'unpublish' | 'archive' | 'delete';
