/* Generated from the shared Python JSON Schema. Do not edit. */

/**
 * @maxItems 3
 */
export type Candidates =
  | []
  | [DiscoveryCandidate]
  | [DiscoveryCandidate, DiscoveryCandidate]
  | [DiscoveryCandidate, DiscoveryCandidate, DiscoveryCandidate];
/**
 * @minItems 1
 * @maxItems 8
 */
export type GapEvidenceIds =
  | [string]
  | [string, string]
  | [string, string, string]
  | [string, string, string, string]
  | [string, string, string, string, string]
  | [string, string, string, string, string, string]
  | [string, string, string, string, string, string, string]
  | [string, string, string, string, string, string, string, string];
export type Hypothesis = true;
export type EstimatedHours = number | null;
export type Niche = string;
export type TargetCustomer = string | null;
export type Text = string;
export type Title = string;
export type Rationale = string;
export type ValidationRunId = string;
export type DebateRounds = number;
/**
 * @maxItems 9
 */
export type Dropped =
  | []
  | [DroppedIdea]
  | [DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea]
  | [DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea, DroppedIdea]
  | [
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea,
      DroppedIdea
    ];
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
export type Reason = string;
export type Title1 = string;
export type CardId = string;
export type EvidenceId = string;
export type IndependentSource = string;
export type Quote = string;
export type RetrievedAt = string;
export type Source = string;
export type Synthetic = boolean;
export type Url = string;
/**
 * @maxItems 24
 */
export type Evidence = Evidence1[];
/**
 * @maxItems 30
 */
export type Missing = string[];
export type Ranking = string;

export interface DiscoveryResult {
  candidates: Candidates;
  debate_rounds: DebateRounds;
  dropped?: Dropped;
  evidence: Evidence;
  missing?: Missing;
  ranking?: Ranking;
}
export interface DiscoveryCandidate {
  gap_evidence_ids: GapEvidenceIds;
  hypothesis?: Hypothesis;
  idea: IdeaInput;
  rationale: Rationale;
  validation_run_id: ValidationRunId;
}
export interface IdeaInput {
  estimated_hours?: EstimatedHours;
  niche?: Niche;
  target_customer?: TargetCustomer;
  text: Text;
  title: Title;
}
export interface DroppedIdea {
  evidence_ids: EvidenceIds;
  reason: Reason;
  title: Title1;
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
