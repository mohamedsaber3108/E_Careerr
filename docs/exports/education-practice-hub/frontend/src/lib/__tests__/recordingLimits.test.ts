import { describe, it, expect } from 'vitest';
import { MAX_RECORDING_BYTES, MAX_RECORDING_SECONDS, recordingLimitNote, recordingLimitReached } from '../recordingLimits';

describe('recording limits', () => {
  it('match the 10 MB proxy limit and the 300 s server limit', () => {
    expect(MAX_RECORDING_BYTES).toBe(10 * 1024 * 1024);
    expect(MAX_RECORDING_SECONDS).toBe(300);
  });

  it('stops before the request body would pass 10 MB, and at 300 s', () => {
    expect(recordingLimitReached(1024, 10)).toBeNull();
    expect(recordingLimitReached(MAX_RECORDING_BYTES - 32 * 1024, 10)).toBe('size');
    expect(recordingLimitReached(1024, 300)).toBe('time');
  });

  it('explains the stop in English and Arabic', () => {
    expect(recordingLimitNote('size', false)).toContain('10 MB');
    expect(recordingLimitNote('time', false)).toContain('5-minute');
    expect(recordingLimitNote('size', true)).toContain('10 ميجابايت');
    expect(recordingLimitNote('time', true)).toContain('5 دقائق');
  });
});
