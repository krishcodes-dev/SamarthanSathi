import { expect, test } from 'vitest';
import { checkCoordinates, checkName, checkReason, checkUnits, MAX_UNITS } from './forms';

test('units are whole numbers within the API bounds', () => {
    expect(checkUnits('5', 1)).toBeNull();
    expect(checkUnits('0', 0)).toBeNull();
    expect(checkUnits('0', 1)).toBe('Enter at least 1.');
    expect(checkUnits('-2', 0)).toBe('Enter at least 0.');
    expect(checkUnits('1.5', 1)).toBe('Enter a whole number.');
    expect(checkUnits('', 1)).toBe('Enter a whole number.');
    expect(checkUnits(String(MAX_UNITS), 1)).toBeNull();
    expect(checkUnits(String(MAX_UNITS + 1), 1)).toMatch(/at most/);
});

test('coordinates must be inside the Mumbai service region', () => {
    expect(checkCoordinates('19.0544', '72.8419')).toBeNull(); // Bandra
    expect(checkCoordinates('18.5204', '73.8567')).toMatch(/outside the Mumbai service region/); // Pune
    expect(checkCoordinates('19.05', '')).toBe('Enter both latitude and longitude.');
    expect(checkCoordinates('abc', '72.8')).toBe('Enter both latitude and longitude.');
});

test('names are trimmed and required; reasons required and bounded', () => {
    expect(checkName('   ', 'provider name')).toBe('Enter a provider name.');
    expect(checkName('  Sion ER ', 'provider name')).toBeNull();
    expect(checkName('x'.repeat(256), 'provider name')).toMatch(/under 255/);
    expect(checkReason('  ')).toBe('Give a reason.');
    expect(checkReason('x'.repeat(501))).toMatch(/under 500/);
});
