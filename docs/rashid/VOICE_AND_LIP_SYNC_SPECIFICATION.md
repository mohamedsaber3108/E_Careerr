# 11. Voice and lip-sync specification

Spec 11, task 13, document 11 of 15 (R10). Status: voice is OFF by owner order (the switches `voice` and
`voice_realtime` are turned off at deploy), so lip-sync waits (matrix row S11-10 stays blocked). This file is the
design so the work can start the day voice is switched on.

## Mouth shapes

Fifteen Oculus visemes, index 0 to 14: `sil, PP, FF, TH, DD, kk, CH, SS, nn, RR, aa, E, I, O, U`. The controller
holds them as 15 weights (`setVisemes(Float32Array)`) and the Rive input `viseme` takes the index of the strongest.

## Where the timings come from

| Source | Used for | How |
|---|---|---|
| The speech provider's word or viseme timings. Amazon Polly is the speech provider already used in `apps/interviews`, and it can return speech marks and visemes; nothing reads them yet (no speech-mark code exists in the repository today) | Live speech | Map each speech mark to a viseme index with a table per language; schedule against the audio clock |
| Rhubarb Lip Sync output | Recorded lines | A tool script reads the audio file and writes a JSON of (time, viseme); run offline by a person, the JSON is committed next to the audio |
| None (no timings available) | Fallback | A simple open-close mouth driven by audio loudness, never random |

## Arabic

Arabic phonemes are mapped to the same fifteen shapes (for example emphatic consonants to `DD` or `SS`, long vowels
to `aa`, `I`, `U`). The table is written with the first Arabic speech provider that is switched on, and tested with
three recorded Egyptian sentences. Until then there is no Arabic lip-sync claim.

## Rules

1. The mouth stops exactly when the audio ends (the controller turns `talking` off and clears the weights).
2. Lip-sync moves only the mouth layer; the face and body keep their own state.
3. Sync is driven by the audio element's clock, not by timers, so a slow device does not drift.
4. Voice never starts by itself. The person turned it on; mute is always one click.
5. No audio is stored by this feature.

## Acceptance

Mouth within 80 ms of the audio on a mid-range phone; no mouth movement while silent; reduced motion shows the text
and a still face with no lip-sync.
