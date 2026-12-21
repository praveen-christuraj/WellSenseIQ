# Operations verification · c55be980

**Overall disposition: NOT RUN / unresolved; no new Operations workflow pass.** The full regression run included Operations nodes but failed overall. This audit did not independently execute authenticated synthetic multi-path create/edit/resave, history revision, filters, print/export, parser/import or planned-survey workflows.

Prior known findings remain open pending fresh verification: editor resave can drop path and permanent occurrence IDs; path-filtered summary attribution did not separate MH/ST hours; identical measured-depth stations on separate branches were rejected as one sequence; rig resolution may use current rather than event-time assignment. See unchanged `docs/reviews/verification-c64d530/operations.md`.

Observed fresh test-node results (including failures) are in `backend-tests.csv`; no broad test failure is reinterpreted as a PASS. Synthetic evidence only is required for any continuation.
