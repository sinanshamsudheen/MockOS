import { useAudioStore } from "./audioStore";
import { useEditorStore } from "./editorStore";
import { useMetricsStore } from "./metricsStore";
import { useNoticeStore } from "./noticeStore";
import { useRoomStore } from "./roomStore";
import { useTranscriptStore } from "./transcriptStore";

export function resetSessionStores(): void {
  useRoomStore.getState().reset();
  useTranscriptStore.getState().reset();
  useMetricsStore.getState().reset();
  useEditorStore.getState().reset();
  useNoticeStore.getState().reset();
  useAudioStore.setState({ botAmplitude: 0, micLevel: 0 });
}
