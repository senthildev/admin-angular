import { TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { ThemeEditor, contrastIssues } from './theme-editor';
import { ThemeService } from '../../core/services/theme.service';
import { presetTheme } from '../../core/services/theme-defaults';
import { Theme } from '../../core/models/site.models';

describe('ThemeEditor', () => {
  let preview: ReturnType<typeof signal<Theme | null>>;
  let modes: (string | null)[];

  beforeEach(() => {
    preview = signal<Theme | null>(null);
    modes = [];
    TestBed.configureTestingModule({
      imports: [ThemeEditor],
      providers: [provideZonelessChangeDetection(), { provide: ThemeService, useValue: { preview, userMode: signal(null), isDark: signal(false), mode: signal("light"), version: signal(0), setUserMode: (m: string | null) => modes.push(m) } }],
    });
  });

  function create() {
    const fixture = TestBed.createComponent(ThemeEditor);
    fixture.componentRef.setInput('theme', presetTheme('orange'));
    fixture.detectChanges();
    return fixture;
  }

  it('previews the edited theme live and clears the preview on destroy', async () => {
    const fixture = create();
    await fixture.whenStable();
    expect(preview()?.preset).toBe('orange');
    (fixture.nativeElement.querySelectorAll('.preset')[2] as HTMLButtonElement).click(); // Blue (after Default, Orange)
    fixture.detectChanges();
    await fixture.whenStable();
    expect(preview()?.light.primary).toBe('#2563EB');
    fixture.destroy();
    expect(preview()).toBeNull();
  });

  it('accepts only valid hex values and marks the theme custom', async () => {
    const fixture = create();
    const hex = fixture.nativeElement.querySelector('input.hex') as HTMLInputElement; // primary
    hex.value = 'not-a-colour';
    hex.dispatchEvent(new Event('change'));
    expect(fixture.componentInstance.theme().light.primary).toBe('#FF3D00');
    hex.value = '#123abc';
    hex.dispatchEvent(new Event('change'));
    expect(fixture.componentInstance.theme().light.primary).toBe('#123ABC');
    expect(fixture.componentInstance.theme().preset).toBe('custom');
  });

  it('flags low-contrast text', () => {
    const t = presetTheme('orange').light;
    expect(contrastIssues(t)).toEqual([]);
    expect(contrastIssues({ ...t, text: '#EEEEEE' }).length).toBeGreaterThan(0);
  });
});
