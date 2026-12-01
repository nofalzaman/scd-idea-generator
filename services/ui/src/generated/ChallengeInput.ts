/* Generated from the shared Python JSON Schema. Do not edit. */

export type BaseRunId = string;
export type Dimension = "demand_pain" | "competition" | "differentiation" | "feasibility" | "risk" | "learning";
/**
 * @minItems 1
 * @maxItems 8
 */
export type EvidenceIds =
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string];
export type Objection = string;

export interface ChallengeInput {
  base_run_id: BaseRunId;
  dimension: Dimension;
  evidence_ids: EvidenceIds;
  objection: Objection;
}
