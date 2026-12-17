import { Controller, Get } from '@nestjs/common';
import { Public } from '../../auth/presentation/decorators/public.decorator';
import { GetAccessibilityPolicyUseCase } from '../application/use-cases/get-accessibility-policy.use-case';

/** Publico: la app lo consulta mientras la persona aun no tiene cuenta. */
@Controller('accessibility')
export class AccessibilityPolicyController {
  constructor(private readonly getPolicy: GetAccessibilityPolicyUseCase) {}

  @Public()
  @Get('policy')
  policy() {
    return this.getPolicy.execute();
  }
}
