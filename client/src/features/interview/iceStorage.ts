// ICE servers for the room are handed over from the create/resume response through
// sessionStorage, keyed by session. Missing or malformed entries fall back to [].
import { z } from "zod";
import type { IceServer } from "@/lib/api";

const iceServersSchema = z.array(
  z.object({
    urls: z.array(z.string()),
    username: z.string().nullish(),
    credential: z.string().nullish(),
  }),
);

const keyFor = (sessionId: string) => `mockos.ice.${sessionId}`;

export function rememberIceServers(sessionId: string, servers: readonly IceServer[]): void {
  try {
    sessionStorage.setItem(keyFor(sessionId), JSON.stringify(servers));
  } catch {
    // Private mode or quota: the room then connects with no extra ICE servers.
  }
}

export function recallIceServers(sessionId: string): IceServer[] {
  try {
    const raw = sessionStorage.getItem(keyFor(sessionId));
    if (!raw) return [];
    const parsed = iceServersSchema.safeParse(JSON.parse(raw));
    return parsed.success ? parsed.data : [];
  } catch {
    return [];
  }
}
