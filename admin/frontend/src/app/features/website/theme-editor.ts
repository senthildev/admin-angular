import { Component, OnDestroy, computed, effect, inject, input, model, signal, untracked } from '@angular/core';
import { MatButton } from '@angular/material/button';
import { MatButtonToggle, MatButtonToggleGroup } from '@angular/material/button-toggle';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { Theme, ThemeMode, ThemePreset, ThemeTokens } from '../../core/models/site.models';
import { ThemeService, contrast, onColor } from '../../core/services/theme.service';
import { THEME_PRESETS, presetTheme } from '../../core/services/theme-defaults';
import { HEX, TOKEN_FIELDS } from './website.models';

type Variant = 'light' | 'dark';

/**
 * Theme editor: presets, light/dark token sets (colour picker + hex), contrast checks and a
 * live preview applied across the whole console through ThemeService.preview (cleared when
 * the editor is destroyed or the preview switch is turned off).
 */
@Component({
  selector: 'adm-theme-editor',
  imports: [MatButton, MatButtonToggle, MatButtonToggleGroup, MatIcon, MatTooltip],
  templateUrl: './theme-editor.html',
  styleUrl: './theme-editor.scss',
})
export class ThemeEditor implements OnDestroy {
  private readonly themeService = inject(ThemeService);

  readonly theme = model.required<Theme>();
  readonly disabled = input(false);

  protected readonly fields = TOKEN_FIELDS;
  protected readonly presets: { id: Exclude<ThemePreset, 'custom'>; label: string }[] = [
    { id: 'default', label: 'Default' }, { id: 'orange', label: 'Orange' }, { id: 'blue', label: 'Blue' }, { id: 'green', label: 'Green' },
    { id: 'purple', label: 'Purple' }, { id: 'slate', label: 'Slate' },
  ];
  protected readonly presetColors = THEME_PRESETS;
  protected readonly variant = signal<Variant>(this.themeService.isDark() ? 'dark' : 'light');
  protected readonly livePreview = signal(true);
  protected readonly tokens = computed(() => this.theme()[this.variant()]);
  protected readonly issues = computed(() => contrastIssues(this.tokens()));
  protected readonly onPrimary = computed(() => onColor(this.tokens().primary));

  constructor() {
    effect(() => {
      const t = this.theme();
      const live = this.livePreview();
      untracked(() => {
        this.themeService.preview.set(live ? t : null);
      });
    });
    // Preview the variant being edited.
    effect(() => {
      const v = this.variant();
      untracked(() => {
        if (this.livePreview()) this.themeService.setUserMode(v);
      });
    });
  }

  private readonly originalMode = this.themeService.userMode();

  ngOnDestroy(): void {
    this.themeService.preview.set(null);
    this.themeService.setUserMode(this.originalMode);
  }

  protected applyPreset(id: Exclude<ThemePreset, 'custom'>): void {
    const p = presetTheme(id);
    this.theme.set({ ...p, defaultMode: this.theme().defaultMode });
  }

  protected setToken(key: keyof ThemeTokens, value: string): void {
    const v = value.trim().toUpperCase();
    const hex = v.startsWith('#') ? v : `#${v}`;
    if (!HEX.test(hex)) return;
    const t = this.theme();
    this.theme.set({ ...t, preset: 'custom', [this.variant()]: { ...t[this.variant()], [key]: hex } });
  }

  protected setMode(mode: ThemeMode): void {
    this.theme.set({ ...this.theme(), defaultMode: mode });
  }

  protected reset(): void {
    this.theme.set(presetTheme('default'));
  }

  protected togglePreview(): void {
    this.livePreview.update((v) => !v);
    if (!this.livePreview()) this.themeService.setUserMode(this.originalMode);
    else this.themeService.setUserMode(this.variant());
  }

  protected valid(value: string): boolean {
    return HEX.test(value);
  }
}

export function contrastIssues(t: ThemeTokens): string[] {
  const out: string[] = [];
  const check = (fg: string, bg: string, min: number, label: string) => {
    if (HEX.test(fg) && HEX.test(bg)) {
      const r = contrast(fg, bg);
      if (r < min) out.push(`${label}: ${r}:1 (needs ${min}:1)`);
    }
  };
  check(t.text, t.surface, 4.5, 'Main text on cards');
  check(t.text, t.background, 4.5, 'Main text on page background');
  check(t.textMuted, t.surface, 3, 'Secondary text on cards');
  check(onColor(t.primary), t.primary, 3, 'Button text on primary');
  return out;
}
