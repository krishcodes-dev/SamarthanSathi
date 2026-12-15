// The backend starts its reason lines with an emoji ("🎯 Final urgency score: 90/100", "⚠️ …",
// "📦 …"). The emoji reads as noise to a screen reader and adds nothing a list doesn't, so it is
// dropped on display; the backend's strings are unchanged. Pictographs, their variation selector
// (U+FE0F), joiners and the space after them go; digits and letters (also "emoji" in Unicode) stay.
const LEADING_EMOJI =
    /^(?:\p{Extended_Pictographic}|\p{Emoji_Modifier}|\u{FE0F}|\u{200D}|\u{20E3})+\s*/u;

/** "⚠️ Life-threatening keyword: 'rising' (+70)" → "Life-threatening keyword: 'rising' (+70)". */
export const stripEmoji = (line: string) => line.replace(LEADING_EMOJI, '');
