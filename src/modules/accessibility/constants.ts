/** Proposito del consentimiento asociado al perfil de accesibilidad. */
export const ACCESSIBILITY_PURPOSE = 'accessibility_profile';

/**
 * Valores PROVISIONALES de mobility_mode y de los rangos: el diagrama no los
 * define. Confirmar con el equipo antes de fijarlos.
 */
export const MOBILITY_MODES = ['walking', 'wheelchair', 'walking_aid', 'other'] as const;
export const MAX_SLOPE_PCT_RANGE = { min: 0, max: 30 } as const;
export const MAX_WALK_M_RANGE = { min: 0, max: 5000 } as const;
export const TRANSFER_TIME_FACTOR_RANGE = { min: 1, max: 3 } as const;
