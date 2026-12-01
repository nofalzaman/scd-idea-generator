/* Generated from the shared Python JSON Schema. Do not edit. */

export type BaseRunId = string;
export type EstimatedHours = number | null;
export type Niche = string;
export type TargetCustomer = string | null;
export type Text = string;
export type Title = string;

export interface WhatIfInput {
  base_run_id: BaseRunId;
  idea: IdeaInput;
}
export interface IdeaInput {
  estimated_hours?: EstimatedHours;
  niche?: Niche;
  target_customer?: TargetCustomer;
  text: Text;
  title: Title;
}
