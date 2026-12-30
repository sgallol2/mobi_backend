/** Puerto de salida hacia Gestion de la Red: version vigente de cada feed. */
export interface NetworkVersionsPort {
  activeVersions(): Promise<Record<string, string>>;
}

export const NETWORK_VERSIONS = Symbol('NETWORK_VERSIONS');
