import { z } from "zod";
import { profileUpdateRequestSchema } from "@/lib/api";

/** FR-ACC-4: resume is a PDF of at most 2 MB (docs/API.md §2, PRD §5.1). */
export const RESUME_MAX_BYTES = 2 * 1024 * 1024;

export const resumeFileSchema = z
  .instanceof(File, { error: "Choose a PDF resume." })
  .refine((file) => file.type === "application/pdf", { error: "The resume must be a PDF." })
  .refine((file) => file.size <= RESUME_MAX_BYTES, {
    error: "The resume must be 2 MB or smaller.",
  });

/** Onboarding form = generated PUT /me/profile body plus client-only rules (FR-ACC-2..4). */
export const onboardingFormSchema = profileUpdateRequestSchema.extend({
  full_name: z.string().trim().min(1, { error: "Enter your name." }).max(200),
  confirm_adult: z.boolean().refine((value) => value, {
    error: "You must be 18 or older to use MockOS.",
  }),
  corpus_consent: z.boolean(),
  resume: resumeFileSchema.optional(),
});

export type OnboardingFormInput = z.input<typeof onboardingFormSchema>;
export type OnboardingFormValues = z.output<typeof onboardingFormSchema>;

export const loginFormSchema = z.object({
  email: z.email({ error: "Enter a valid email address." }),
});

export type LoginFormValues = z.infer<typeof loginFormSchema>;

/** Only same-origin relative paths may be used as the post-login destination. */
export function safeNextPath(next: string | undefined): string {
  return next?.startsWith("/") === true && !next.startsWith("//") && !next.startsWith("/\\")
    ? next
    : "/dashboard";
}
