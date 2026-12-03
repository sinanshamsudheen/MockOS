// Public re-export surface of the generated API client (docs/REPO_STRUCTURE.md §5.1:
// gen/** is imported only through this file or feature hooks). Never edit src/gen.

export * from "@/gen/api/hooks";
export * from "@/gen/api/types";
export * from "@/gen/api/zod";
export type {
  AgentId,
  ClientMessage,
  CodeResultMessage,
  Phase,
  Pose,
  ServerMessage,
  SessionNoticeMessage,
  TtsFallbackMessage,
} from "@/gen/realtime";
export { ApiError, setTokenGetter } from "@/lib/http";
