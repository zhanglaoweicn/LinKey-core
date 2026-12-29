/**
 * How long the writer has to pause before the workspace writes to the server.
 * Long enough that a sentence in progress does not fire a request per keystroke,
 * short enough that someone who stops typing sees "Saved" on their own.
 *
 * Kept in its own module so the debounce window can be shortened in tests
 * instead of waiting out the real delay.
 */
export const NOTE_AUTOSAVE_DELAY_MS = 900
