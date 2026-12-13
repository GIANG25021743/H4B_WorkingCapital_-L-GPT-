# V2 QA remediation (internal)

| Finding | Change | Remaining limit |
|---|---|---|
| BUG-001 negative after repayment | 26-week ledger, full coverage and safety gate; all six V1 unsafe profiles not selected | Bullet maturity and weekly resolution assumptions only |
| BUG-002 missing named source | Dated IDs and amounts; cap by weekly inflow; block insufficient principal+cost coverage | Aggregate plausibility only, RM confirmation required |
| BUG-003 late disbursement | Block late critical date or unverified bridge | Daily schedule not available |
| BUG-004 tenor | Enforce actual product max, no speculative renewal | Actual contract schedule not available |
| BUG-005 invalid input | Fail closed on CIC/segment/collateral/ratios etc. | Schema supports supplied legal forms only |
| BUG-006 mixed customer | Identity checks on weekly, AR, orders and documents | No multi-user API implemented |
| BUG-007 negative/missing inflow/outflow | Reject negative or unparsable input | Reversals need explicit upstream handling |
| BUG-008 product documentation | Product-specific checklist by source, common documents separated, conditional status | Checklist assumptions, not official bank requirements |
| BUG-009 reason strings | Retain all R01–R10 violations, report 13 discrepancies | 671/684 exact reasons, 684/684 labels |
| BUG-010 regression/packaging | Auto test, dynamic dataset counts, CI config; internal practice warning | Windows/CI not executed; official submission package not created |

Stress testing results are a risk warning, not a test failure: 839/841 base candidates become negative in one or more hypothetical stress scenarios. All are kept invisible to customers and require mitigation and RM review. 364 cases have insufficient evidence for a full candidate, distinct from ineligibility. 25 structural deficit cases and 120 no-need cases have no selected financing. No actual loan approval. See `outputs/test_report.json` and `outputs/unit_test_log.txt` for actual run results.
