export interface NavItem {
  label: string;
  icon: string;
  route?: string;
  /** Shown only when the user holds this permission (any of, if an array). */
  permission?: string | string[];
  children?: NavItem[];
  /** Feature Settings module id: hidden while that module is switched off. */
  feature?: string;
  /** Special action instead of navigation. */
  action?: 'logout';
}

/** Exactly six top-level entries, in this order. Roles & Permissions live under Users;
 * Payment Settings under Payment. */
export const NAVIGATION: NavItem[] = [
  { label: 'Dashboard', icon: 'space_dashboard', route: '/dashboard', permission: 'dashboard.view' },
  { label: 'Users', icon: 'group', route: '/users', permission: 'users.view', feature: 'users' },
  { label: 'Feeds', icon: 'dynamic_feed', route: '/feeds', permission: 'feeds.view', feature: 'feeds' },
  { label: 'Channel', icon: 'forum', route: '/channels', permission: 'channel.view', feature: 'channel' },
  { label: 'Payment', icon: 'payments', route: '/payments', permission: 'payment.view', feature: 'payment' },
  {
    label: 'Settings',
    icon: 'settings',
    children: [
      { label: 'Profile', icon: 'person', route: '/settings/profile', permission: 'profile.view' },
      { label: 'Security', icon: 'shield_lock', route: '/settings/security', permission: 'security.view' },
      { label: 'Subscription', icon: 'workspace_premium', route: '/settings/subscription', permission: 'subscription.view', feature: 'subscription' },
      { label: 'Website Settings', icon: 'web', route: '/settings/website', permission: 'website_settings.view', feature: 'website' },
      { label: 'Backup Settings', icon: 'backup', route: '/settings/backup', permission: 'backup_settings.view', feature: 'backup' },
      { label: 'AI Model', icon: 'neurology', route: '/settings/ai', permission: 'ai.view', feature: 'ai' },
      { label: 'API & Integrations', icon: 'api', route: '/settings/developers', permission: 'api.view', feature: 'api' },
      { label: 'Feature Settings', icon: 'toggle_on', route: '/settings/features', permission: 'features.view' },
      { label: 'Logout', icon: 'logout', action: 'logout' },
    ],
  },
];
