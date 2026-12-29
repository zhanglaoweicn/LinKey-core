/**
 * How many question-bank entries the picker pulls per request. The picker keeps
 * paging until the bank is exhausted or the ceiling below is hit, so this value
 * only sets the chunk size — not how many entries a writer can reach.
 */
export const QUESTION_BANK_PAGE_SIZE = 200;

/**
 * Ceiling on entries the picker will pull into the panel. The search box filters
 * the loaded list client-side, so an unbounded bank would keep the panel firing
 * sequential requests for rows the writer will never scroll to.
 */
export const MAX_QUESTION_BANK_ENTRIES = 1000;
