import type { Provider } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { ROUTE_PLANNER } from '../../../application/ports/route-planner.port';
import { OtpRoutePlanner } from './otp-route-planner';

export const otpRoutePlannerProvider: Provider = {
  provide: ROUTE_PLANNER,
  inject: [ConfigService],
  useFactory: (config: ConfigService) =>
    new OtpRoutePlanner(config.get<string>('OTP_BASE_URL'), Number(config.get('OTP_MAX_CONCURRENT') ?? 4)),
};
