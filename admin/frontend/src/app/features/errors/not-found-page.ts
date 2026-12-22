import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MatButton } from '@angular/material/button';
import { StateView } from '../../shared/components/state';

@Component({
  selector: 'adm-not-found-page',
  imports: [RouterLink, MatButton, StateView],
  template: `<div class="adm-card"><adm-state icon="travel_explore" title="Page not found" message="The page you're looking for doesn't exist." />
    <p class="center"><a mat-stroked-button routerLink="/dashboard">Back to dashboard</a></p></div>`,
  styles: `.center { text-align: center; padding-bottom: 24px; margin: 0; }`,
})
export class NotFoundPage {}
