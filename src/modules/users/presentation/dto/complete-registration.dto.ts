import { IsInt, Min } from 'class-validator';

/** Versiones de los documentos que la persona acepto en la app (deben ser las vigentes). */
export class CompleteRegistrationDto {
  @IsInt()
  @Min(1)
  acceptedTermsVersion: number;

  @IsInt()
  @Min(1)
  acceptedDataPolicyVersion: number;
}
