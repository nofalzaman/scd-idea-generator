/* Generated from the shared Python JSON Schema. Do not edit. */

export type CreatedAt = string;
export type Error = string | null;
export type Id = string;
export type IdeaId = string;
export type EstimatedHours = number | null;
export type Niche = string;
export type TargetCustomer = string | null;
export type Text = string;
export type Title = string;
export type IdeaId1 = string | null;
export type Kind = "validate" | "discover";
export type Compute = "laptop" | "free_gpu" | "paid";
export type Goal = "startup" | "portfolio" | "course_project";
export type HoursPerWeek = number;
/**
 * @maxItems 20
 */
export type Interests =
  | []
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ]
  | [
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string,
      string
    ];
/**
 * @maxItems 30
 */
export type Skills = string[];
export type TeamSize = number;
export type UserId = string;
export type Version = number;
export type WeeksAvailable = number;
export type RequestId = string | null;
export type UserId1 = string;
export type Pending = {
  [k: string]: unknown;
} | null;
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
export type IdeaId2 = string;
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
export type Version1 = number;
export type WhatWouldMakeGo = {
  [k: string]: unknown;
}[];
export type RunId1 = string;
export type Status1 =
  | "QUEUED"
  | "RUNNING"
  | "WAITING_CLARIFICATION"
  | "WAITING_APPROVAL"
  | "SUCCEEDED"
  | "DECLINED"
  | "FAILED"
  | "TIMED_OUT"
  | "CANCELLED";
export type UserId2 = string;
export type Version2 = number;

export interface RunSnapshot {
  created_at: CreatedAt;
  error: Error;
  id: Id;
  idea_id: IdeaId;
  input: RunCreate;
  pending: Pending;
  result: Verdict | null;
  run_id: RunId1;
  status: Status1;
  user_id: UserId2;
  version: Version2;
}
export interface RunCreate {
  idea: IdeaInput;
  idea_id?: IdeaId1;
  kind?: Kind;
  profile: Profile;
  request_id?: RequestId;
  user_id: UserId1;
}
export interface IdeaInput {
  estimated_hours?: EstimatedHours;
  niche?: Niche;
  target_customer?: TargetCustomer;
  text: Text;
  title: Title;
}
export interface Profile {
  compute: Compute;
  goal: Goal;
  hours_per_week: HoursPerWeek;
  interests: Interests;
  skills: Skills;
  team_size: TeamSize;
  user_id: UserId;
  version?: Version;
  weeks_available: WeeksAvailable;
}
export interface Verdict {
  confidence: Confidence;
  evidence?: Evidence;
  explanation: Explanation;
  gates: Gates;
  idea_id: IdeaId2;
  missing: Missing;
  run_id: RunId;
  score: Score;
  scores: Scores;
  sensitivity: Sensitivity;
  stability: Stability;
  synthetic?: Synthetic1;
  thresholds: Thresholds;
  verdict: Decision;
  version: Version1;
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
