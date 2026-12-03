"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  ApiError,
  giftRedeemRequestSchema,
  identityGetMeQueryKey,
  useIdentityRedeemGiftCode,
} from "@/lib/api";
import { formatDate } from "./dates";

type GiftCodeForm = { code: string };

/** Redeems a gift code (POST /gift-codes/redeem) and extends the access window. */
export function GiftCodeRedeem() {
  const queryClient = useQueryClient();
  const redeem = useIdentityRedeemGiftCode();
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const form = useForm<GiftCodeForm>({
    resolver: zodResolver(giftRedeemRequestSchema),
    defaultValues: { code: "" },
  });
  const codeError = form.formState.errors.code?.message;

  async function onSubmit({ code }: GiftCodeForm) {
    setMessage(null);
    try {
      const result = await redeem.mutateAsync({ body: { code } });
      await queryClient.invalidateQueries({ queryKey: identityGetMeQueryKey() });
      form.reset({ code: "" });
      setMessage({
        kind: "ok",
        text: `Access extended until ${formatDate(result.access_until)}.`,
      });
    } catch (error) {
      setMessage({
        kind: "error",
        text:
          error instanceof ApiError
            ? (error.detail ?? error.message)
            : "Could not redeem that code.",
      });
    }
  }

  return (
    <form className="flex flex-col gap-xs" onSubmit={form.handleSubmit(onSubmit)} noValidate>
      <Label htmlFor="gift-code">Have a gift code?</Label>
      <div className="flex flex-wrap items-start gap-xs">
        <Input
          id="gift-code"
          className="max-w-xs"
          autoComplete="off"
          aria-invalid={codeError ? true : undefined}
          aria-describedby={codeError ? "gift-code-error" : undefined}
          {...form.register("code")}
        />
        <Button type="submit" variant="outline" disabled={redeem.isPending}>
          Redeem code
        </Button>
      </div>
      {codeError ? (
        <p id="gift-code-error" role="alert" className="text-caption text-danger">
          {codeError}
        </p>
      ) : null}
      {message ? (
        <p
          role={message.kind === "error" ? "alert" : "status"}
          className={
            message.kind === "ok" ? "text-body-sm text-success" : "text-body-sm text-danger"
          }
        >
          {message.text}
        </p>
      ) : null}
    </form>
  );
}
