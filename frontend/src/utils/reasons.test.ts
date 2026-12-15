import { expect, test } from 'vitest';
import { stripEmoji } from './reasons';

test.each([
    ['🎯 Final urgency score: 90/100', 'Final urgency score: 90/100'],
    ["⚠️ Life-threatening keyword: 'rising' (+70)", "Life-threatening keyword: 'rising' (+70)"],
    ['📦 Need type: food (+20)', 'Need type: food (+20)'],
    ['👨‍👩‍👧 Family mentioned', 'Family mentioned'],
    ['Food need: +20', 'Food need: +20'], // nothing to strip
    ['3 people trapped', '3 people trapped'], // a leading digit is text, not an emoji
    ['Distance 5.0 km 📍', 'Distance 5.0 km 📍'], // only a leading one
])('%s → %s', (line, shown) => {
    expect(stripEmoji(line)).toBe(shown);
});
