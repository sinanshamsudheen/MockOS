// Self-hosted Monaco: bundle monaco-editor + its workers with Vite instead of letting
// @monaco-editor/react fetch it from a CDN at runtime (CSP: script-src 'self', no third-party).
import { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";

const workerUrl = (path: string): URL => new URL(path, import.meta.url);

self.MonacoEnvironment = {
  getWorker(_workerId: string, label: string) {
    const url =
      label === "typescript" || label === "javascript"
        ? workerUrl("../../../node_modules/monaco-editor/esm/vs/language/typescript/ts.worker.js")
        : workerUrl("../../../node_modules/monaco-editor/esm/vs/editor/editor.worker.js");
    return new Worker(url, { type: "module" });
  },
};

loader.config({ monaco });
