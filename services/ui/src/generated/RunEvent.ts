/* Generated from the shared Python JSON Schema. Do not edit. */

export type Agent = string;
export type CostUsd = number;
export type Kind = "state" | "agent" | "tool" | "spend" | "clarification" | "approval" | "result" | "error" | "cache";
export type Message = string;
export type RunId = string;
export type Sequence = number;
export type Ts = string;

export interface RunEvent {
  agent: Agent;
  cost_usd?: CostUsd;
  data?: Data;
  kind: Kind;
  message: Message;
  run_id: RunId;
  sequence: Sequence;
  ts?: Ts;
}
export interface Data {
  [k: string]: unknown;
}
