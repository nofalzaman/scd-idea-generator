/* Generated from the shared Python JSON Schema. Do not edit. */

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
export type Id = string;
export type Objection = string;
export type Supported = true;
/**
 * @maxItems 30
 */
export type AcceptedObjections = AcceptedObjection[];
export type EvidenceIds1 = string[];
export type Objection1 = string;
export type Reason = string;
export type Status = "accepted" | "defended" | "unverified" | "already_applied";
export type EstimatedHours = number | null;
export type Niche = string;
export type TargetCustomer = string | null;
export type Text = string;
export type Title = string;
export type CardId = string;
export type EvidenceId = string;
export type IndependentSource = string;
export type Quote = string;
export type RetrievedAt = string;
export type Source = string;
export type Synthetic = boolean;
export type Url = string;
export type Evidence = Evidence1[];
export type DuplicateEvidenceIds = string[];
export type DuplicateProduct = string | null;
export type EstimatedHours1 = number | null;
export type LegalSafetyBlocker = string | null;
export type IdeaId = string;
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
export type RunId = string;
export type Confidence = number;
/**
 * @maxItems 50
 */
export type EvidenceIds2 = string[];
export type Model = string;
export type Reason1 = string;
export type RubricVersion = string;
export type Score = number | null;
export type Scores = DimensionScore[];
export type Version1 = number;
export type OriginalScores = DimensionScore[];

export interface ScoredEvaluation {
  accepted_objections?: AcceptedObjections;
  challenge?: ChallengeOutcome | null;
  idea: IdeaInput;
  input: VerdictInput;
  original_scores: OriginalScores;
}
export interface AcceptedObjection {
  dimension: Dimension;
  evidence_ids: EvidenceIds;
  id: Id;
  objection: Objection;
  supported?: Supported;
}
export interface ChallengeOutcome {
  dimension: Dimension;
  evidence_ids: EvidenceIds1;
  objection: Objection1;
  reason: Reason;
  status: Status;
}
export interface IdeaInput {
  estimated_hours?: EstimatedHours;
  niche?: Niche;
  target_customer?: TargetCustomer;
  text: Text;
  title: Title;
}
export interface VerdictInput {
  evidence: Evidence;
  facts: GateFacts;
  idea_id: IdeaId;
  profile: Profile;
  run_id: RunId;
  scores: Scores;
  version?: Version1;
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
export interface GateFacts {
  duplicate_evidence_ids?: DuplicateEvidenceIds;
  duplicate_product?: DuplicateProduct;
  estimated_hours?: EstimatedHours1;
  legal_safety_blocker?: LegalSafetyBlocker;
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
export interface DimensionScore {
  confidence: Confidence;
  dimension: Dimension;
  evidence_ids: EvidenceIds2;
  features?: Features;
  model: Model;
  reason: Reason1;
  rubric_version: RubricVersion;
  score: Score;
}
export interface Features {
  [k: string]: unknown;
}
