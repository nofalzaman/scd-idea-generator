/* Generated from the shared Python JSON Schema. Do not edit. */

export type IdeaId = string | null;
export type Mode = "fixture" | "real";
export type RunId = string;
export type Status =
  | "QUEUED"
  | "RUNNING"
  | "WAITING_CLARIFICATION"
  | "WAITING_APPROVAL"
  | "SUCCEEDED"
  | "DECLINED"
  | "FAILED"
  | "TIMED_OUT"
  | "CANCELLED";

export interface StartRunReply {
  idea_id?: IdeaId;
  mode: Mode;
  run_id: RunId;
  status: Status;
}
