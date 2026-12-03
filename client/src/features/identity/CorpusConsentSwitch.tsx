"use client";

import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { CORPUS_CONSENT_TEXT } from "./consent";

type CorpusConsentSwitchProps = {
  id: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
};

/** FR-ACC-3: separate, explicit, default-off corpus consent. Revocable at any time. */
export function CorpusConsentSwitch({
  id,
  checked,
  onCheckedChange,
  disabled = false,
}: CorpusConsentSwitchProps) {
  return (
    <div className="flex items-start gap-md rounded-lg border border-hairline bg-surface-1 p-md">
      <Switch
        id={id}
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        aria-describedby={`${id}-help`}
        className="mt-xxs"
      />
      <div className="flex flex-col gap-xxs">
        <Label htmlFor={id} className="text-body-sm text-ink">
          {CORPUS_CONSENT_TEXT}
        </Label>
        <p id={`${id}-help`} className="text-caption text-ink-subtle">
          Off unless you turn it on. You can change this any time in Settings.
        </p>
      </div>
    </div>
  );
}
