// Self-hosted Monaco: bundle monaco-editor + its workers with Vite instead of letting
// @monaco-editor/react fetch it from a CDN at runtime (CSP: script-src 'self', no third-party).
import { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import TsWorker from "monaco-editor/esm/vs/language/typescript/ts.worker?worker";

self.MonacoEnvironment = {
  getWorker(_workerId: string, label: string) {
    return label === "typescript" || label === "javascript" ? new TsWorker() : new EditorWorker();
  },
};

loader.config({ monaco });
