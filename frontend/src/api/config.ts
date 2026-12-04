export type FrontendDataMode = 'mock' | 'api';

/**
 * Mock mode keeps unfinished screens interactive without pretending that
 * unsupported Django endpoints exist. API mode never silently falls back.
 */
export const FRONTEND_DATA_MODE: FrontendDataMode =
  import.meta.env?.VITE_DATA_MODE === 'api' ? 'api' : 'mock';

export const isApiMode = FRONTEND_DATA_MODE === 'api';
