import { IsIn, IsOptional, IsString, MaxLength } from 'class-validator';
import { FRESHNESS_STATUSES, FreshnessStatus } from '../../domain/value-objects/freshness.vo';
import { MATCH_STATUSES, MatchStatus } from '../../domain/value-objects/match-result.vo';

export class ListVehicleStatesDto {
  @IsOptional()
  @IsString()
  @MaxLength(64)
  routeId?: string;

  @IsOptional()
  @IsIn(MATCH_STATUSES as string[])
  matchStatus?: MatchStatus;

  @IsOptional()
  @IsIn(FRESHNESS_STATUSES as string[])
  freshness?: FreshnessStatus;
}
