import { z } from "zod";

// Only genuinely public values may reach the browser (docs/SECURITY.md §2, CODING_STANDARDS §1.5).
// NEXT_PUBLIC_* must be referenced literally so the bundler can inline them.
const publicEnvSchema = z.object({
  NEXT_PUBLIC_SUPABASE_URL: z.url(),
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: z.string().min(1),
  NEXT_PUBLIC_API_BASE_URL: z.url(),
  /** "enabled" starts MSW with Kubb-generated handlers (dev/test only, no backend needed). */
  NEXT_PUBLIC_API_MOCKING: z.enum(["enabled", "disabled"]).default("disabled"),
  /** "fake" drives the boardroom with the scripted transport (dev/test); "webrtc" is real. */
  NEXT_PUBLIC_VOICE_TRANSPORT: z.enum(["webrtc", "fake"]).default("webrtc"),
});

export type PublicEnv = z.infer<typeof publicEnvSchema>;

export const env: PublicEnv = publicEnvSchema.parse({
  NEXT_PUBLIC_SUPABASE_URL: process.env.NEXT_PUBLIC_SUPABASE_URL ?? "http://localhost:54321",
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY:
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "public-anon-key-placeholder",
  NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000",
  NEXT_PUBLIC_API_MOCKING: process.env.NEXT_PUBLIC_API_MOCKING,
  NEXT_PUBLIC_VOICE_TRANSPORT: process.env.NEXT_PUBLIC_VOICE_TRANSPORT,
});
