export type ValidationStatus = 'PENDING' | 'PASSED' | 'WARNINGS' | 'FAILED';

/** Una version publicada de un GTFS (feed). Es inmutable: un zip distinto es otra version. */
export interface FeedVersion {
  feedVersionId: string;
  /** metro, alimentadoras, integrados, buses... */
  feedId: string;
  version: string;
  /** Ruta del disco o, en AWS, s3://... */
  sourceUri: string;
  checksum: string;
  validationStatus: ValidationStatus;
  isActive: boolean;
  publishedAt: Date | null;
  publishedBy: string | null;
}

export const isValidated = (v: FeedVersion): boolean =>
  v.validationStatus === 'PASSED' || v.validationStatus === 'WARNINGS';
