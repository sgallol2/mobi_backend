import { SetMetadata } from '@nestjs/common';

export const ALLOW_UNREGISTERED_KEY = 'allowUnregistered';
/**
 * La ruta acepta personas ciudadanas que aun no completan el registro (terminos y politica de datos).
 * Sin este decorador, RegistrationGuard las rechaza con 403 REGISTRATION_INCOMPLETE.
 */
export const AllowUnregistered = () => SetMetadata(ALLOW_UNREGISTERED_KEY, true);
