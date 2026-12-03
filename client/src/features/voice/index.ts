// Public surface of the voice feature. Other features import only from here.
export { FakeTransport } from "./fake/FakeTransport";
export { MicCheck, type MicCheckProps } from "./MicCheck";
export { parseServerMessage, serverMessageSchema } from "./protocol";
export { type RouteDeps, type RouteResult, routeServerMessage } from "./routing";
export { CAPTIONS as FAKE_CAPTIONS, FAKE_SCRIPT } from "./script";
export { useVoiceActions, type VoiceActions } from "./useVoiceActions";
export { VoiceProvider, type VoiceProviderProps } from "./VoiceProvider";
