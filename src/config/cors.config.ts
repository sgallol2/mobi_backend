/**
 * Allowed web origins (CORS), comma-separated. Empty = no CORS: the native mobile app does not
 * need it; only web clients (Expo web, admin panel) served from another origin do.
 */
export function parseCorsOrigins(value: string | undefined): string[] {
  return (value ?? '')
    .split(',')
    .map((origin: string): string => origin.trim().replace(/\/$/, ''))
    .filter(Boolean);
}
