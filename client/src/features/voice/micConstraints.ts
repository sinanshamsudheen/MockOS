/** Mic processing the room requires (docs/FRONTEND.md §3). */
export const MIC_CONSTRAINTS = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
} as const satisfies MediaTrackConstraints;

/**
 * SmallWebRTCTransport opens the mic with `getUserMedia({ audio: true })` and exposes no
 * constraint option, so enforce the processing on the live track instead.
 * Resolves false when there is no track or the browser rejects a constraint.
 */
export async function applyMicConstraints(track: MediaStreamTrack | undefined): Promise<boolean> {
  if (!track || typeof track.applyConstraints !== "function") return false;
  try {
    await track.applyConstraints(MIC_CONSTRAINTS);
    return true;
  } catch {
    return false;
  }
}
