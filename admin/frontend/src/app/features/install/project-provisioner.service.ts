import { Injectable } from '@angular/core';
import { FirebaseWebConfig } from '../../core/models/site.models';

export interface CloudProject {
  projectId: string;
  displayName: string;
}

/**
 * Talks to Google Cloud / Firebase Management APIs with the installer's own Google OAuth token
 * (scope cloud-platform), to list Firebase projects or create a new one and fetch its web
 * config. Nothing here is stored; the token lives only in memory for this wizard.
 */
@Injectable({ providedIn: 'root' })
export class ProjectProvisioner {
  private token = '';

  setToken(token: string): void {
    this.token = token;
  }

  get hasToken(): boolean {
    return !!this.token;
  }

  async listFirebaseProjects(): Promise<CloudProject[]> {
    const out: CloudProject[] = [];
    let pageToken = '';
    do {
      const r = await this.call<{ results?: CloudProject[]; nextPageToken?: string }>(
        `https://firebase.googleapis.com/v1beta1/projects?pageSize=100${pageToken ? `&pageToken=${pageToken}` : ''}`,
      );
      out.push(...(r.results ?? []).map((p) => ({ projectId: p.projectId, displayName: p.displayName || p.projectId })));
      pageToken = r.nextPageToken ?? '';
    } while (pageToken && out.length < 500);
    return out;
  }

  /** Creates a Google Cloud project, adds Firebase, enables the APIs the console needs. */
  async createProject(projectId: string, displayName: string, onStep: (msg: string) => void): Promise<void> {
    onStep('Creating the Google Cloud project…');
    const op = await this.call<{ name: string }>('https://cloudresourcemanager.googleapis.com/v3/projects', 'POST', { projectId, displayName });
    await this.wait(`https://cloudresourcemanager.googleapis.com/v3/${op.name}`);
    onStep('Adding Firebase…');
    const fb = await this.call<{ name: string }>(`https://firebase.googleapis.com/v1beta1/projects/${projectId}:addFirebase`, 'POST', {});
    await this.wait(`https://firebase.googleapis.com/v1beta1/${fb.name}`);
    for (const api of ['identitytoolkit.googleapis.com', 'firestore.googleapis.com', 'firebasestorage.googleapis.com']) {
      onStep(`Enabling ${api}…`);
      const s = await this.call<{ name?: string; done?: boolean }>(`https://serviceusage.googleapis.com/v1/projects/${projectId}/services/${api}:enable`, 'POST', {});
      if (s.name && !s.done) await this.wait(`https://serviceusage.googleapis.com/v1/${s.name}`);
    }
    onStep('Creating the Firestore database…');
    try {
      const db = await this.call<{ name: string }>(`https://firestore.googleapis.com/v1/projects/${projectId}/databases?databaseId=(default)`, 'POST', {
        locationId: 'asia-south1',
        type: 'FIRESTORE_NATIVE',
      });
      await this.wait(`https://firestore.googleapis.com/v1/${db.name}`);
    } catch (e) {
      if (!String(e).includes('ALREADY_EXISTS')) throw e;
    }
  }

  /** Makes sure the project has a web app, enables email/password sign-in, returns the web config. */
  async webConfig(projectId: string, onStep: (msg: string) => void): Promise<FirebaseWebConfig> {
    onStep('Looking for a web app…');
    const apps = await this.call<{ apps?: { appId: string }[] }>(`https://firebase.googleapis.com/v1beta1/projects/${projectId}/webApps`);
    let appId = apps.apps?.[0]?.appId;
    if (!appId) {
      onStep('Registering a web app…');
      const op = await this.call<{ name: string }>(`https://firebase.googleapis.com/v1beta1/projects/${projectId}/webApps`, 'POST', { displayName: 'Admin Panel' });
      const done = await this.wait<{ response?: { appId: string } }>(`https://firebase.googleapis.com/v1beta1/${op.name}`);
      appId = done.response?.appId;
    }
    if (!appId) throw new Error('Firebase did not return a web app.');
    onStep('Enabling email/password sign-in…');
    await this.call(
      `https://identitytoolkit.googleapis.com/admin/v2/projects/${projectId}/config?updateMask=signIn.email.enabled,signIn.email.passwordRequired`,
      'PATCH',
      { signIn: { email: { enabled: true, passwordRequired: true } } },
    ).catch(() => undefined); // reported later by the server's config check if it failed
    onStep('Fetching the web config…');
    return this.call<FirebaseWebConfig>(`https://firebase.googleapis.com/v1beta1/projects/${projectId}/webApps/${appId}/config`);
  }

  private async wait<T = unknown>(url: string, timeoutMs = 180_000): Promise<T> {
    const start = Date.now();
    for (;;) {
      const op = await this.call<{ done?: boolean; error?: { message: string } } & T>(url);
      if (op.error) throw new Error(op.error.message);
      if (op.done) return op;
      if (Date.now() - start > timeoutMs) throw new Error('Google Cloud is taking too long. Check the Firebase console and try again.');
      await new Promise((r) => setTimeout(r, 2500));
    }
  }

  private async call<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
    if (!this.token) throw new Error('Sign in with Google first.');
    const r = await fetch(url, {
      method,
      headers: { Authorization: `Bearer ${this.token}`, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const json = (await r.json().catch(() => ({}))) as { error?: { message?: string; status?: string } };
    if (!r.ok) throw new Error(json.error?.message ?? json.error?.status ?? `Google Cloud request failed (${r.status}).`);
    return json as T;
  }
}
