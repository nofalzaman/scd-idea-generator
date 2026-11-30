# Intentional README conflict

Aoun PR #27 and Nofal PR #28 started from the same dev commit and edited the same harmless README baseline sentence. After #27 merged, #28 had a real content conflict.

![GitHub conflict before resolution](conflict-before.png)

The user captured this screenshot before the resolution was pushed. It shows README.md in conflict, successful existing checks and the disabled merge action. The crop does not include the PR title; attribution is supported by the linked PR and actual merge output in [intentional-conflict.txt](intentional-conflict.txt).

- First PR: https://github.com/nofalzaman/scd-idea-generator/pull/27
- Conflict and resolution PR: https://github.com/nofalzaman/scd-idea-generator/pull/28
- Resolution commit: c29c2d6 (a merge commit retaining both application and platform baseline statements).

Post-resolution checks and review must pass before integration. Automated cross-account review is AI-assisted technical review, not independent human sign-off.
