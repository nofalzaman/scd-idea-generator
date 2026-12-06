# Student-captured Discover screenshots

Provided by the students on 1 December 2026. Original images are copied without editing.

| Evidence | What it shows |
| --- | --- |
| [Discover intake](discover-intake.png) | Niche/general intake and the experimental-evidence banner. The historical breadcrumb still says Validate; the selected navigation is Discover. |
| [Missing evidence](discover-missing-evidence.png) | A completed search with no verified ideas; the gap analyst could not verify candidate premises. This is not a useful-recommendation or model-quality pass. |
| [History](discover-history.png) | The saved Developer Workflow Tools search appears in the student's history. |
| [Completed activity](discover-activity.png) | Retained retrieval/agent/spend/result activity. The run is already complete; this static screenshot does not establish live streaming timing. |

The API diagnostic in ../deployed-discover.json separately checks retry, approval and reopening/history links. These images do not show a passing ranked candidate list, an approval prompt or a cited positive verdict. Those outcomes are not inferred from them.

## Student version screenshots â€” 1 December 2026

- [Version comparison](version-comparison.png): PR Ready v1 and v2, all six dimensions correctly marked Abstained. Both results are INSUFFICIENT_EVIDENCE, using profile 2.
- [What-if version 2](whatif-version2.png): the completed v2 result, 40 estimated person-hours, 240 available hours, and explicit missing scores. Passing hard gates do not establish a supported GO score.
- [Concrete edit](whatif-input.png): the saved 40-hour estimate and the new-version action. This shows the input view, not a challenge outcome or cache-hit event.

These version screenshots are student-supplied and preserved without editing. The later challenge and retrieval-cache captures are listed below; the API diagnostic separately records those workflow paths.

## Challenge and cache screenshots

- [Challenge outcome](challenge-outcome.png) shows an unverified PR Ready challenge. The dimension had no supported numeric claim and the score was preserved.
- [Retrieval cache hit](cache-hit.png) shows a live retrieval cache hit and a separate scoring cache miss while Validate was running.

Historical screenshots may display Recorded spend $0.0000. That old timeline summed default event values and does not establish measured provider charges or operating cost. The updated interface reads explicit cost observation coverage, shows unmeasured costs honestly, and identifies a measured zero only for a known additional no-call cache increment. Original screenshots remain unchanged.
