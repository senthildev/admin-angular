import { Pipe, PipeTransform } from '@angular/core';
import { money } from './payments.api';

@Pipe({ name: 'money' })
export class MoneyPipe implements PipeTransform {
  transform(minor: number | null | undefined, currency = 'INR'): string {
    return money(minor, currency);
  }
}
