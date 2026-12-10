import { IsBoolean, IsIn, IsInt, IsNumber, IsOptional, Max, Min } from 'class-validator';
import {
  MAX_SLOPE_PCT_RANGE,
  MAX_WALK_M_RANGE,
  MOBILITY_MODES,
  TRANSFER_TIME_FACTOR_RANGE,
} from '../../domain/value-objects/accessibility-constraints.vo';

/** PUT = reemplazo completo: los campos opcionales omitidos vuelven a su valor por defecto. */
export class PutAccessibilityProfileDto {
  /** Obligatorio solo cuando aun no hay consentimiento vigente (primera vez o tras revocar). */
  @IsOptional()
  @IsInt()
  acceptedPolicyVersion?: number;

  @IsIn(MOBILITY_MODES as unknown as string[])
  mobilityMode: string;

  @IsOptional()
  @IsBoolean()
  stepFreeRequired?: boolean;

  @IsOptional()
  @IsNumber()
  @Min(MAX_SLOPE_PCT_RANGE.min)
  @Max(MAX_SLOPE_PCT_RANGE.max)
  maxSlopePct?: number | null;

  @IsOptional()
  @IsInt()
  @Min(MAX_WALK_M_RANGE.min)
  @Max(MAX_WALK_M_RANGE.max)
  maxWalkM?: number | null;

  @IsOptional()
  @IsNumber()
  @Min(TRANSFER_TIME_FACTOR_RANGE.min)
  @Max(TRANSFER_TIME_FACTOR_RANGE.max)
  transferTimeFactor?: number;

  @IsOptional()
  @IsBoolean()
  audioGuidance?: boolean;

  @IsOptional()
  @IsBoolean()
  highContrast?: boolean;
}
