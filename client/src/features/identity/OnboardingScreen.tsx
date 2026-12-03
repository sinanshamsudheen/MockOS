"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import {
  ApiError,
  branch,
  identityGetMeQueryKey,
  type ProfileUpdateRequest,
  useIdentityUpdateConsent,
  useIdentityUpdateProfile,
  useIdentityUploadResume,
  useInterviewListModes,
} from "@/lib/api";
import { CorpusConsentSwitch } from "./CorpusConsentSwitch";
import { branchLabel } from "./labels";
import {
  type OnboardingFormInput,
  type OnboardingFormValues,
  onboardingFormSchema,
} from "./schemas";

const branchKeys = Object.values(branch);

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  return "Something went wrong. Please try again.";
}

function toProfileRequest(values: OnboardingFormValues): ProfileUpdateRequest {
  const college = values.college?.trim() ?? "";
  return {
    full_name: values.full_name,
    branch: values.branch,
    college: college === "" ? null : college,
    graduation_year: values.graduation_year ?? null,
    target_companies: values.target_companies ?? [],
    confirm_adult: values.confirm_adult,
  };
}

/** FR-ACC-2/3/4: profile, 18+ confirmation, corpus consent and optional resume, then /dashboard. */
export function OnboardingScreen() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const modes = useInterviewListModes();
  const updateProfile = useIdentityUpdateProfile();
  const updateConsent = useIdentityUpdateConsent();
  const uploadResume = useIdentityUploadResume();
  const [serverError, setServerError] = useState<string | null>(null);
  const companies = modes.data?.companies ?? [];

  const form = useForm<OnboardingFormInput, unknown, OnboardingFormValues>({
    resolver: zodResolver(onboardingFormSchema),
    defaultValues: {
      full_name: "",
      college: "",
      graduation_year: null,
      target_companies: [],
      confirm_adult: false,
      corpus_consent: false,
    },
  });
  const { errors, isSubmitting } = form.formState;

  async function onSubmit(values: OnboardingFormValues) {
    setServerError(null);
    try {
      await updateProfile.mutateAsync({ body: toProfileRequest(values) });
      await updateConsent.mutateAsync({ body: { corpus_consent: values.corpus_consent } });
      if (values.resume) {
        const upload = await uploadResume.mutateAsync({ body: { file: values.resume } });
        toast.success(`Resume received. Parsing status: ${upload.parse_status}.`);
      }
      await queryClient.invalidateQueries({ queryKey: identityGetMeQueryKey() });
      router.push("/dashboard");
    } catch (error) {
      setServerError(errorMessage(error));
    }
  }

  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-lg p-lg">
      <header className="flex flex-col gap-xs">
        <h1 className="text-headline text-ink">Set up your profile</h1>
        <p className="text-body text-ink-muted">
          This takes a minute. You can change most of it later in Settings.
        </p>
      </header>

      <form className="flex flex-col gap-lg" onSubmit={form.handleSubmit(onSubmit)} noValidate>
        <div className="flex flex-col gap-xs">
          <Label htmlFor="onboarding-name">Full name</Label>
          <Input
            id="onboarding-name"
            autoComplete="name"
            aria-invalid={errors.full_name ? true : undefined}
            aria-describedby={errors.full_name ? "onboarding-name-error" : undefined}
            {...form.register("full_name")}
          />
          <FieldError id="onboarding-name-error" message={errors.full_name?.message} />
        </div>

        <fieldset className="flex flex-col gap-xs">
          <legend className="mb-xs text-body-sm text-ink">Branch</legend>
          <Controller
            control={form.control}
            name="branch"
            render={({ field }) => (
              <RadioGroup
                value={field.value ?? ""}
                onValueChange={field.onChange}
                className="flex flex-wrap gap-md"
              >
                {branchKeys.map((key) => (
                  <div key={key} className="flex items-center gap-xs">
                    <RadioGroupItem value={key} id={`branch-${key}`} />
                    <Label htmlFor={`branch-${key}`}>{branchLabel[key]}</Label>
                  </div>
                ))}
              </RadioGroup>
            )}
          />
          <FieldError id="onboarding-branch-error" message={errors.branch?.message} />
        </fieldset>

        <div className="flex flex-col gap-xs">
          <Label htmlFor="onboarding-college">College (optional)</Label>
          <Input
            id="onboarding-college"
            autoComplete="organization"
            {...form.register("college")}
          />
        </div>

        <div className="flex flex-col gap-xs">
          <Label htmlFor="onboarding-graduation-year">Graduation year (optional)</Label>
          <Controller
            control={form.control}
            name="graduation_year"
            render={({ field }) => (
              <Input
                id="onboarding-graduation-year"
                type="number"
                inputMode="numeric"
                min={1990}
                max={2100}
                name={field.name}
                ref={field.ref}
                onBlur={field.onBlur}
                aria-invalid={errors.graduation_year ? true : undefined}
                value={field.value ?? ""}
                onChange={(event) =>
                  field.onChange(event.target.value === "" ? null : Number(event.target.value))
                }
              />
            )}
          />
          <FieldError id="onboarding-year-error" message={errors.graduation_year?.message} />
        </div>

        <fieldset className="flex flex-col gap-xs">
          <legend className="mb-xs text-body-sm text-ink">Target companies (optional)</legend>
          {companies.length === 0 ? (
            <p className="text-caption text-ink-subtle">Loading companies...</p>
          ) : null}
          <Controller
            control={form.control}
            name="target_companies"
            render={({ field }) => (
              <div className="grid gap-xs sm:grid-cols-2">
                {companies.map((company) => {
                  const selected = field.value?.includes(company.slug) ?? false;
                  return (
                    <div key={company.slug} className="flex items-center gap-xs">
                      <Checkbox
                        id={`company-${company.slug}`}
                        checked={selected}
                        onCheckedChange={(checked) => {
                          const current = field.value ?? [];
                          field.onChange(
                            checked === true
                              ? [...current, company.slug]
                              : current.filter((slug) => slug !== company.slug),
                          );
                        }}
                      />
                      <Label htmlFor={`company-${company.slug}`}>{company.name}</Label>
                    </div>
                  );
                })}
              </div>
            )}
          />
        </fieldset>

        <div className="flex items-start gap-xs">
          <Controller
            control={form.control}
            name="confirm_adult"
            render={({ field }) => (
              <Checkbox
                id="onboarding-adult"
                checked={field.value}
                onCheckedChange={(checked) => field.onChange(checked === true)}
                aria-invalid={errors.confirm_adult ? true : undefined}
                aria-describedby={errors.confirm_adult ? "onboarding-adult-error" : undefined}
              />
            )}
          />
          <div className="flex flex-col gap-xxs">
            <Label htmlFor="onboarding-adult">I confirm I am 18 or older.</Label>
            <FieldError id="onboarding-adult-error" message={errors.confirm_adult?.message} />
          </div>
        </div>

        <Controller
          control={form.control}
          name="corpus_consent"
          render={({ field }) => (
            <CorpusConsentSwitch
              id="onboarding-corpus-consent"
              checked={field.value}
              onCheckedChange={field.onChange}
            />
          )}
        />

        <div className="flex flex-col gap-xs">
          <Label htmlFor="onboarding-resume">Resume (optional, PDF up to 2 MB)</Label>
          <Controller
            control={form.control}
            name="resume"
            render={({ field }) => (
              <Input
                id="onboarding-resume"
                type="file"
                accept="application/pdf"
                name={field.name}
                ref={field.ref}
                onBlur={field.onBlur}
                aria-invalid={errors.resume ? true : undefined}
                aria-describedby={errors.resume ? "onboarding-resume-error" : undefined}
                onChange={(event) => field.onChange(event.target.files?.[0])}
              />
            )}
          />
          <FieldError id="onboarding-resume-error" message={errors.resume?.message} />
        </div>

        {serverError ? (
          <p role="alert" className="text-body-sm text-danger">
            {serverError}
          </p>
        ) : null}

        <Button type="submit" disabled={isSubmitting} className="self-start">
          Save and continue
        </Button>
      </form>
    </main>
  );
}

function FieldError({ id, message }: { id: string; message: string | undefined }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="text-caption text-danger">
      {message}
    </p>
  );
}
