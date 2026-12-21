/**
 * Limits for a recorded interview answer. They match the server (INTERVIEW_AUDIO_MAX_BYTES and
 * INTERVIEW_AUDIO_MAX_SECONDS) and the reverse proxy, which refuses request bodies over 10 MB.
 */
export const MAX_RECORDING_BYTES = 10 * 1024 * 1024;
export const MAX_RECORDING_SECONDS = 300;

export type RecordingLimit = 'size' | 'time' | null;

/** Which limit a recording has reached, if any. A little room is kept for the multipart envelope. */
export function recordingLimitReached(bytes: number, seconds: number): RecordingLimit {
  if (bytes >= MAX_RECORDING_BYTES - 64 * 1024) return 'size';
  if (seconds >= MAX_RECORDING_SECONDS) return 'time';
  return null;
}

export function recordingLimitNote(limit: Exclude<RecordingLimit, null>, isAr: boolean): string {
  if (limit === 'size') {
    return isAr
      ? 'توقف التسجيل لأنه بلغ الحد الأقصى للحجم (10 ميجابايت). سيتم إرسال ما سجلته.'
      : 'Recording stopped at the 10 MB limit. What you recorded will be sent.';
  }
  return isAr
    ? 'توقف التسجيل بعد 5 دقائق، وهو الحد الأقصى. سيتم إرسال ما سجلته.'
    : 'Recording stopped at the 5-minute limit. What you recorded will be sent.';
}
