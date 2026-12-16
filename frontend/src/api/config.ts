export type FrontendDataMode = 'mock' | 'api';

const requestedMode = import.meta.env?.VITE_DATA_MODE;

// A production bundle must never default to mock data. Development remains
// explicitly selectable so unfinished screens can still be worked on safely.
if (import.meta.env?.PROD === true && requestedMode !== 'api') {
  throw new Error('Production builds must set VITE_DATA_MODE=api. Mock mode is development-only.');
}

/**
 * Mock mode keeps unfinished screens interactive without pretending that
 * unsupported Django endpoints exist. API mode never silently falls back.
 */
export const FRONTEND_DATA_MODE: FrontendDataMode = requestedMode === 'api' ? 'api' : 'mock';

export const isApiMode = FRONTEND_DATA_MODE === 'api';
