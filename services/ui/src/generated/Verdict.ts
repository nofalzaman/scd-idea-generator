/* Generated from the shared Python JSON Schema. Do not edit. */

export type Confidence = number;
export type CardId = string;
export type EvidenceId = string;
export type IndependentSource = string;
export type Quote = string;
export type RetrievedAt = string;
export type Source = string;
export type Synthetic = boolean;
export type Url = string;
export type Evidence = Evidence1[];
export type Explanation = string;
export type Reason = string;
export type Status = "pass" | "fail" | "unknown" | "not_checked";
export type IdeaId = string;
export type Missing = string[];
export type RunId = string;
export type Score = number | null;
export type Confidence1 = number;
export type Dimension = "demand_pain" | "competition" | "differentiation" | "feasibility" | "risk" | "learning";
/**
 * @maxItems 50
 */
export type EvidenceIds = string[];
export type Model = string;
export type Reason1 = string;
export type RubricVersion = string;
export type Score1 = number | null;
export type Scores = DimensionScore[];
export type Delta = number;
export type Parameter = string;
export type Score2 = number;
export type Decision = "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";
export type Sensitivity = SensitivityCase[];
export type Stability = "STABLE" | "BORDERLINE";
export type Synthetic1 = boolean;
export type Version = number;
export type WhatWouldMakeGo = {
  [k: string]: unknown;
}[];

export interface Verdict {
  confidence: Confidence;
  evidence?: Evidence;
  explanation: Explanation;
  gates: Gates;
  idea_id: IdeaId;
  missing: Missing;
  run_id: RunId;
  score: Score;
  scores: Scores;
  sensitivity: Sensitivity;
  stability: Stability;
  synthetic?: Synthetic1;
  thresholds: Thresholds;
  verdict: Decision;
  version: Version;
  versions: Versions;
  weakest_dimension: Dimension | null;
  weights: Weights;
  what_would_make_go: WhatWouldMakeGo;
}
export interface Evidence1 {
  card_id: CardId;
  evidence_id: EvidenceId;
  independent_source: IndependentSource;
  quote: Quote;
  retrieved_at: RetrievedAt;
  source: Source;
  synthetic?: Synthetic;
  url: Url;
}
export interface Gates {
  [k: string]: GateResult;
}
export interface GateResult {
  reason: Reason;
  status: Status;
}
export interface DimensionScore {
  confidence: Confidence1;
  dimension: Dimension;
  evidence_ids: EvidenceIds;
  features?: Features;
  model: Model;
  reason: Reason1;
  rubric_version: RubricVersion;
  score: Score1;
}
export interface Features {
  [k: string]: unknown;
}
export interface SensitivityCase {
  delta: Delta;
  parameter: Parameter;
  score: Score2;
  verdict: Decision;
}
export interface Thresholds {
  [k: string]: number;
}
export interface Versions {
  [k: string]: string;
}
export interface Weights {
  [k: string]: number;
}
