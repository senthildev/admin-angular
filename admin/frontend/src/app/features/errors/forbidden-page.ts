import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { StateView } from '../../shared/components/state';

@Component({
  selector: 'adm-forbidden-page',
  imports: [RouterLink, MatButton, StateView],
  template: `<div class="adm-card"><adm-state icon="lock" title="You don't have access to this page"
    message="Ask a Super Admin to update your role if you need it." /><p class="center"><a mat-stroked-button routerLink="/dashboard">Back to dashboard</a></p></div>`,
  styles: `.center { text-align: center; padding-bottom: 24px; margin: 0; }`,
})
export class ForbiddenPage {}
