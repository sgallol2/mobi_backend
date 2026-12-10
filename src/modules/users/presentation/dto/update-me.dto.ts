import { IsIn, IsOptional } from 'class-validator';

export class UpdateMeDto {
  @IsOptional()
  @IsIn(['es', 'en'])
  language?: string;
}
