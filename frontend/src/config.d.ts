// Vite exposes only these public dashboard preferences to browser code.
declare const __DASHBOARD__: Readonly<{
  history_seconds: number
  refresh_ms: number
  retry_ms: number
  max_retry_ms: number
}>
