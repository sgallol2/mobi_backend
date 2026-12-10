import { Inject, Injectable } from '@nestjs/common';
import { Consent } from '../../domain/entities/consent.entity';
import { ACCESSIBILITY_QUERIES, AccessibilityQueries } from '../ports/accessibility-queries.port';

@Injectable()
export class ListConsentsUseCase {
  constructor(@Inject(ACCESSIBILITY_QUERIES) private readonly queries: AccessibilityQueries) {}

  execute(userId: string): Promise<Consent[]> {
    return this.queries.listConsents(userId);
  }
}
