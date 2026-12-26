export const RATE = 16000;       // what the model hears: 16 kHz mono

/** 16-bit mono WAV from samples between -1 and 1. */
export function wav(samples, rate = RATE) {
  const v = new DataView(new ArrayBuffer(44 + samples.length * 2)), word = (at, s) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); word(8, "WAVEfmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  word(36, "data"); v.setUint32(40, samples.length * 2, true);
  samples.forEach((x, i) => v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, x)) * 32767, true));
  return v.buffer;
}

/** Where the first long number is in a text. Those are what speech gets wrong. */
export const longNumber = (text) => { const m = /\d[\d\s-]{3,}\d/.exec(text); return m && [m.index, m.index + m[0].length]; };
