import {
  type PipecatClientOptions,
  type RTVIEventCallbacks,
  RTVIMessage,
  type RTVIMessage as RTVIMessageType,
  type Tracks,
  Transport,
  type TransportState,
} from "@pipecat-ai/client-js";
import { FAKE_SCRIPT, planScript, type ScriptEntry } from "../script";
import { type BotAudioSource, createBotAudioSource } from "./botAudio";

export type FakeTransportOptions = {
  /** Playback speed; 1 = script timing, 10 = ten times faster. */
  speed?: number;
  script?: readonly ScriptEntry[];
};

/**
 * A real Pipecat Transport that plays the scripted interview instead of dialing a server.
 * Emits the same wire-level RTVI messages a server would (docs/API.md §4.1, standard RTVI
 * transcription/speaking events), so routing is exercised end to end.
 */
export class FakeTransport extends Transport {
  /** Client messages the app sent (editor.focus, candidate.request_repeat, ...). */
  readonly sent: RTVIMessageType[] = [];
  private readonly speed: number;
  private readonly script: readonly ScriptEntry[];
  private timers: ReturnType<typeof setTimeout>[] = [];
  private audio: BotAudioSource | undefined;
  private micEnabled = false;

  constructor(options: FakeTransportOptions = {}) {
    super();
    this.speed = options.speed ?? 1;
    this.script = options.script ?? FAKE_SCRIPT;
  }

  initialize(options: PipecatClientOptions, messageHandler: (ev: RTVIMessageType) => void): void {
    this._options = options;
    this._callbacks = (options.callbacks ?? {}) as RTVIEventCallbacks;
    this._onMessage = messageHandler;
    this.state = "disconnected";
  }

  async initDevices(): Promise<void> {
    this.state = "initializing";
    this.state = "initialized";
  }

  _validateConnectionParams(): unknown {
    return undefined;
  }

  async _connect(_params?: unknown): Promise<void> {
    this.state = "connecting";
    this.audio = createBotAudioSource();
    this.audio?.resume();
    if (this.audio) this._callbacks.onTrackStarted?.(this.audio.track);
    this.state = "connected";
    this._callbacks.onConnected?.();
  }

  sendReadyMessage(): void {
    this.state = "ready";
    // PipecatClient.connect() resolves on bot-ready, so the fake answers it like a server does.
    this.push(new RTVIMessage("bot-ready", { version: "2.4.0" }));
    this.startScript();
  }

  async _disconnect(): Promise<void> {
    this.state = "disconnecting";
    this.stopScript();
    this.audio?.dispose();
    this.audio = undefined;
    this.state = "disconnected";
  }

  get state(): TransportState {
    return this._state;
  }

  set state(state: TransportState) {
    if (this._state === state) return;
    this._state = state;
    this._callbacks.onTransportStateChanged?.(state);
  }

  async getAllMics(): Promise<MediaDeviceInfo[]> {
    return [];
  }
  async getAllCams(): Promise<MediaDeviceInfo[]> {
    return [];
  }
  async getAllSpeakers(): Promise<MediaDeviceInfo[]> {
    return [];
  }
  updateMic(): void {}
  updateCam(): void {}
  updateSpeaker(): void {}
  get selectedMic(): MediaDeviceInfo | Record<string, never> {
    return {};
  }
  get selectedCam(): MediaDeviceInfo | Record<string, never> {
    return {};
  }
  get selectedSpeaker(): MediaDeviceInfo | Record<string, never> {
    return {};
  }
  enableMic(enable: boolean): void {
    this.micEnabled = enable;
  }
  enableCam(): void {}
  enableScreenShare(): void {}
  get isCamEnabled(): boolean {
    return false;
  }
  get isMicEnabled(): boolean {
    return this.micEnabled;
  }
  get isSharingScreen(): boolean {
    return false;
  }

  sendMessage(message: RTVIMessageType): void {
    this.sent.push(message);
  }

  tracks(): Tracks {
    return this.audio ? { local: {}, bot: { audio: this.audio.track } } : { local: {} };
  }

  private push(message: RTVIMessageType): void {
    this._onMessage(message);
  }

  private startScript(): void {
    this.stopScript();
    for (const { delayMs, entry } of planScript(this.script, this.speed)) {
      this.timers.push(setTimeout(() => this.emit(entry), delayMs));
    }
  }

  private stopScript(): void {
    for (const timer of this.timers) clearTimeout(timer);
    this.timers = [];
  }

  private emit(entry: ScriptEntry): void {
    switch (entry.kind) {
      case "server":
        this.push(new RTVIMessage("server-message", entry.message));
        return;
      case "bot-speaking":
        this.push(new RTVIMessage(entry.on ? "bot-started-speaking" : "bot-stopped-speaking", {}));
        this.audio?.setSpeaking(entry.on);
        return;
      case "bot-text":
        this.push(new RTVIMessage("bot-output", { text: entry.text, output_type: "sentence" }));
        return;
      case "candidate-text":
        this.push(
          new RTVIMessage("user-input", {
            text: entry.text,
            input_type: "transcription",
            final: true,
            timestamp: new Date().toISOString(),
            user_id: "candidate",
          }),
        );
        return;
    }
  }
}
