import { Inject, Injectable } from '@nestjs/common';
import { ACCESSIBILITY_POLICY_VERSION } from '../policy-version.token';

/** Version vigente de la politica de datos de accesibilidad (la app la muestra antes del registro). */
@Injectable()
export class GetAccessibilityPolicyUseCase {
  constructor(@Inject(ACCESSIBILITY_POLICY_VERSION) private readonly currentPolicyVersion: number) {}

  execute(): { version: number } {
    return { version: this.currentPolicyVersion };
  }
}
