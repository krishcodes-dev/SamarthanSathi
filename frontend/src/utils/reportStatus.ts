// After a report is sent on the site: what happens next, in one line. The same words as the API's
// reporter_messages.NEXT_STEP, which the bots send; the status sentences come from the API itself
// (GET /status/{code} returns them), so every channel says the same.
export const NEXT_STEP =
    'A dispatcher sees it in their queue, most urgent first. Keep this code to check on it.';
