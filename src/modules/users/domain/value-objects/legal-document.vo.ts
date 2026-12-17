/**
 * Documentos que la persona ciudadana acepta para registrarse. Ambos son obligatorios.
 * El consentimiento de datos SENSIBLES (perfil de accesibilidad) no esta aqui: es opcional
 * (Decreto 1377 de 2013, art. 6: ninguna actividad se condiciona a entregar datos sensibles)
 * y lo administra el modulo accessibility.
 */
export enum LegalDocument {
  TermsOfService = 'terms_of_service',
  PersonalDataPolicy = 'personal_data_policy',
}

/** Version vigente de cada documento. */
export type LegalVersions = Record<LegalDocument, number>;
