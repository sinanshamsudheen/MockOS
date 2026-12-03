"use client";

import type { Monaco } from "@monaco-editor/react";
import { lazy, Suspense } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import { palette } from "@/lib/tokens";

/** Monaco is ~MBs and touches `window`; load it only when the panel is shown. */
const MonacoEditor = lazy(async () => {
  await import("./monacoSetup");
  return import("@monaco-editor/react");
});

export const MONACO_THEME = "mockos-dark";

/** Monaco takes token rule colours without the leading `#`. */
const bare = (hex: string): string => hex.slice(1);

function defineMockosTheme(monaco: Monaco): void {
  monaco.editor.defineTheme(MONACO_THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: bare(palette["ink-tertiary"]), fontStyle: "italic" },
      { token: "keyword", foreground: bare(palette.primary) },
      { token: "string", foreground: bare(palette["agent-hr"]) },
      { token: "number", foreground: bare(palette["agent-stress"]) },
    ],
    colors: {
      "editor.background": palette["surface-1"],
      "editor.foreground": palette.ink,
      "editorLineNumber.foreground": palette["ink-tertiary"],
      "editorLineNumber.activeForeground": palette["ink-subtle"],
      "editor.lineHighlightBackground": palette["surface-2"],
      "editor.selectionBackground": palette["hairline-strong"],
      "editorCursor.foreground": palette.primary,
      "editorWidget.background": palette["surface-3"],
      "editorWidget.border": palette.hairline,
      focusBorder: palette["primary-focus"],
    },
  });
}

export type CodeEditorProps = {
  language: string;
  value: string;
  /** Accessible name for the editor region and its text area. */
  label: string;
  onChange: (value: string) => void;
  onFocusChange: (focused: boolean) => void;
};

export function CodeEditor({ language, value, label, onChange, onFocusChange }: CodeEditorProps) {
  return (
    <Suspense fallback={<Skeleton className="h-full w-full" />}>
      <MonacoEditor
        height="100%"
        language={language}
        value={value}
        theme={MONACO_THEME}
        beforeMount={defineMockosTheme}
        onChange={(next) => onChange(next ?? "")}
        onMount={(editor) => {
          editor.onDidFocusEditorText(() => onFocusChange(true));
          editor.onDidBlurEditorText(() => onFocusChange(false));
        }}
        options={{
          ariaLabel: label,
          automaticLayout: true,
          fontFamily: "Geist Mono Variable, ui-monospace, monospace",
          fontSize: 13,
          minimap: { enabled: false },
          scrollBeyondLastLine: false,
          tabSize: 4,
          wordWrap: "on",
        }}
        wrapperProps={{ role: "region", "aria-label": label, className: "h-full w-full" }}
      />
    </Suspense>
  );
}
