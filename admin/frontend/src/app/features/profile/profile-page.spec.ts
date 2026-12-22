import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { ProfilePage } from './profile-page';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/auth/auth.service';
import { Profile } from './profile.models';

const PROFILE: Profile = {
  uid: 'u1', displayName: 'Olivia', username: 'olivia', email: 'o@example.com', emailVerified: true, pendingEmail: '',
  phone: '', phoneVerified: false, photoURL: '', address: '', state: '', postalCode: '', country: 'India', language: 'en',
  timezone: 'Asia/Kolkata', role: 'super_admin', status: 'active', createdAt: null, lastLoginAt: null,
};

describe('ProfilePage', () => {
  let patched: unknown[];

  beforeEach(() => {
    patched = [];
    TestBed.configureTestingModule({
      imports: [ProfilePage],
      providers: [
        provideZonelessChangeDetection(), provideRouter([]), provideNoopAnimations(),
        { provide: ApiService, useValue: { get: async () => PROFILE, patch: async (_p: string, b: unknown) => { patched.push(b); return { ...PROFILE, ...(b as object) }; } } },
        { provide: AuthService, useValue: { can: () => true, loadMe: async () => null } },
      ],
    });
  });

  async function create() {
    const fixture = TestBed.createComponent(ProfilePage);
    fixture.detectChanges();
    await fixture.whenStable();
    return fixture;
  }

  it('loads the profile and starts pristine (no unsaved changes)', async () => {
    const fixture = await create();
    expect(fixture.componentInstance.form.controls.displayName.value).toBe('Olivia');
    expect(fixture.componentInstance.hasUnsavedChanges()).toBe(false);
  });

  it('validates username and postal code before saving', async () => {
    const fixture = await create();
    const f = fixture.componentInstance.form;
    f.controls.username.setValue('a@b'); // @ is reserved for email sign-in
    f.controls.username.markAsDirty();
    f.controls.postalCode.setValue('@@');
    expect(f.controls.username.invalid).toBe(true);
    expect(f.controls.postalCode.invalid).toBe(true);
    await fixture.componentInstance.save();
    expect(patched).toEqual([]);
  });

  it('sends only changed fields and becomes pristine after saving', async () => {
    const fixture = await create();
    const f = fixture.componentInstance.form;
    f.controls.state.setValue('Tamil Nadu');
    f.controls.state.markAsDirty();
    expect(fixture.componentInstance.hasUnsavedChanges()).toBe(true);
    await fixture.componentInstance.save();
    expect(patched).toEqual([{ state: 'Tamil Nadu' }]);
    expect(fixture.componentInstance.hasUnsavedChanges()).toBe(false);
  });
});
