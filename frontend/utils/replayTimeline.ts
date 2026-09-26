export const TRACE_START_HOURS = -48;
export const TRACE_END_HOURS = 48;
export const TRACE_STEP_HOURS = 2;

// Keep the previously chosen 0.4 seconds per simulated hour while showing
// one visible state every two hours.
export const TRACE_TICK_MS = TRACE_STEP_HOURS * 400;
