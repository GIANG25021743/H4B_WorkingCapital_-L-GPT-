# Hack4Biz Round 2 — Topic 1 | Working Capital Engine V2 QA Fixed

**Internal development package.** Synthetic dataset as of 03/12/2026. Not real financing advice, approval, disbursement or a complete AI MVP. Output is for RM review only; no customer publication path exists. The official case and Appendix A are binding; `docs/recommendation-logic.md` is baseline guidance. No official BRD or newer clarifications log was supplied.

## Run

Python 3.10+ (tested locally on Linux Python 3.13.5; other environments not yet verified). No third-party dependencies or API keys.

```sh
python run.py
```

The command recomputes batch outputs, verifies them and runs all unit tests, returning nonzero on failure. On Windows use `run_windows.bat` or `py -3 run.py`. Individual commands: `python engine.py`, `python evaluate.py`, `python verify.py`, `python -m unittest discover -s tests -v`. Files are UTF-8 BOM CSV. Run from the project directory. CI workflow provided for Windows/Linux and Python 3.10/3.13, not yet executed on GitHub. Do not publish the practice set; this ZIP is for internal QA, not direct competition submission. Before submission, exclude practice set, practice-derived expected/actual outputs, and internal reconciliation data; arrange private CI test fixtures separately. This internal version requires those fixtures to run the full regression suite.

## Architecture

- `engine.py`: validated case/product input; deterministic weekly forecast and 10 Appendix A rule groups. Eligibility independent of need, amount, tenor and credit approval.
- `baseline_evaluate.py`: original illustrative amounts, cost and scoring for comparison only; no executable batch selection.
- `safety.py`: source traceability, strict tenor/deadline, 26-week simulation, stress and product-specific documentation checklist.
- `evaluate.py`: internal candidate filtering and comparison; structural loss/no need override; never approves or publishes.
- `verify.py`, `tests/`: reconciliation, original and new regression tests.
- `data/`: six unmodified input CSVs from BTC; `docs/`: original case, guidance, examples; `original_outputs/`: initial team output preserved for comparison only; `practice_set/`: internal tests only.

## Method and decisions

Weekly end balance = opening + expected inflow − expected outflow. Week 1 = 03–09 Dec 2026. Cash deficit = max(0, −min(end balance)). BTC safety buffer = max(14/30 monthly OPEX, VND 30m), rounded to nearest thousand (half-even); need = max(0, buffer − min balance), rounded up to million. BRD comparison = 25% OPEX, rounded to thousand; includes buffer-only cases. The old `nhu_cau_vay_moi_brd25_vnd` column is **arithmetic residual only**, not validated new borrowing need. Structural deficit baseline = gross margin < OPEX ratio − 0.005 and BTC need > monthly OPEX. No actual ML model is trained; provided forecast inflows/outflows are used unchanged.

Appendix A R01–R10 preserved. Invalid CIC (outside 1–5), invalid business type, contradictory collateral type/value, negative flow, bad identity, invalid amounts/rates/tenor cause fail-closed validation errors. Profile type whitelist comes from dataset; future legal forms require explicit mapping. 13 practice reason strings differ due to rule priority/wording; all violation codes and messages retained, no hardcoded labels. Dataset labels used only after calculations for comparison.

Baseline amount = min(need, cap, advance rate × source value if applicable), existing limit uses case rate and limit, unsecured REV cap 2bn. Cost = simple interest actual days/365 plus one-off fee; estimated annual rate uses illustrative CIC interpolation. Score follows baseline. V2 additionally requires full funding coverage (no unverified top-up), disbursement no later than critical payment date (no assumed bridge), use duration <= actual max tenor, dated named source coverage >= principal + interest/fee, and every simulated week-end balance >= BTC buffer. All are conservative team assumptions rather than extra Appendix A rules. Blocked products remain visible for comparison; no automatic conclusion that business is credit-ineligible. No verified bridge funding or multi-product combination simulated.

Named sources: invoice/order ID, expected date, outstanding/contract balance; source-specific products use the baseline matched record, general products consider eligible dated receipts between disbursement and repayment. Entire receipts must fit available aggregate weekly inflow (greedy latest-first allocation, not an optimal solver). This is a plausibility check, not proof of receipt allocation, assignment, confirmation or exclusivity. No receipt is added to forecast again. Harvest uses a conditional proxy: harvest-week inflow minus the larger adjacent-week inflow and known dated invoice/order receipts, floored at zero. No extra inflow is added. RM must verify the harvest amount, buyer and date; this is not a confirmed receivable. General invoices may be unconfirmed; RM must verify actual receipt, source availability, no double pledge and consistency with weekly aggregate. Lack of proof is a blocker, not an invented replacement receipt. For general products repayment is aligned to forecast recovery date; minimum 7 days, with named receipts on/before that date. Sources are not guaranteed to remain unspent before maturity; model checks net cash feasibility, not earmarked cash.

Post-financing simulation assumes one draw, bullet principal and all interest/fee at maturity. Week-end model only; no daily cash ordering, installment amortization, upfront fees or verified product contract. Stress scenarios: weekly inflows ×0.95 and outflows ×1.05 throughout the horizon; separately shift selected named receipts by 14 days without changing repayment date (receipts moved past horizon are not received within 26 weeks). Both are hypothetical, not probability estimates. Stress negative results do not pass as safe recommendations: retained solely as internal conditional candidates requiring risk mitigation and RM review. No customer output or approval. Actual product repayment schedule, existing principal payments, taxes and potential double counting must be reconciled; weekly forecast includes recurring interest according to data dictionary, but completeness of principal repayment is not established. The simulator does not silently add existing debt again.

Product-specific paperwork is an **assumed checklist**, not verified missing documents or actual bank policy. Dataset only provides common documents; all product-specific documents remain to verify. No claim of loan readiness.

## Testing results (local)

| Metric | Result |
|---|---:|
| Cases / weekly rows | 1,350 / 35,100 |
| All product pairs / in-scope | 33,750 / 18,200 |
| Eligible pairs | 5,929 |
| Practice cashflow | 50/50 |
| Practice eligibility | 684/684; TP 218, TN 466, FP 0, FN 0 |
| Exact first rejection reason | 671/684 |
| Unit/regression tests | 45/45 |
| Aggregate checks | 25/25 |
| Internal candidates passing base gates | 841 |
| Of candidates, negative weeks under base | 0 |
| Of candidates, negative weeks in at least one stress scenario | 839 |
| No need / structural deficit / insufficient evidence | 120 / 25 / 364 |

## Four demo cases

- SME0009: need VND 5.306bn. Compare MB-WC and VPB-REV (and other eligible products). Both cover need but named receipts fitting forecast total only VND 1.684823bn under this conservative allocation; repayment evidence insufficient. Do not issue a financing recommendation. Review inventory sale/receivable schedule, contract and cash-flow reconciliation. Show VPBank as comparison only, not as approved alternative. The earlier MB recommendation is no longer selected.
- SME1091: need VND 4.035bn; P-VPB-FACT internal conditional candidate, named AR-SME1091-0061 VND 5.519bn due 11 Feb 2027, base minimum VND 877.296m. Stress risk remains. Verify assignment, receipt, actual fee and schedule, document completeness, stress mitigation; compare other VPBank products and early collection. No products outside VPBank scope.
- SME0007: need VND 3.349bn but structural loss; no loan candidate. Address continuing operating losses, reduce costs, improve gross margin and collections.
- SME1350: no need; eligible products do not imply borrowing; no loan candidate.

## Outputs

`du_doan_nhu_cau_von_1350_cases.csv`, `chi_tiet_so_du_26_tuan_1350_cases.csv`: forecast and need; `eligibility_all_pairs.csv`, `eligibility_in_scope.csv`: R01–R10; `financing_evaluations_draft.csv`: baseline score plus stricter safety checks, evidence, documents; `recommendations_draft.csv`: internal decisions and comparisons; `post_financing_simulations.csv`: detailed base/stress weekly ledger; `demo_4_cases_*.csv`: demonstration extracts; `test_report.json`, `unit_test_log.txt`, `verification_log.txt`: reproducible QA evidence; `practice_*`: internal comparison; `original_csv_*`: original input reconciliation. `docs/QA_FIX_REPORT.md`: defect resolution and limitations.

## Semantic intent routing (RM and SME chatbots)

`semantic_router.py` recognises what a question means, not only which keywords it contains, using a local embedding model (no API key, no data leaves the machine).
Intent examples live in `analysis_skill/intents/rm.json` and `sme.json`; add paraphrases there, no code change needed.
It only routes: numbers still come from the deterministic branches and `number_guard`. Regex rules run first, the router handles what they miss.

- Install: `pip install fastembed numpy`. First start downloads the model (about 1 GB, `paraphrase-multilingual-mpnet-base-v2`) into `.semantic_cache/`. Lighter option: `SEMANTIC_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (about 0.2 GB, less accurate; re-run the quality test).
- If the packages or model are unavailable the chatbots behave as before. Disable with `SEMANTIC_ROUTER=off` (tests and CI do).
- Quality check: `tests/semantic_eval.json` holds questions that are not in the example files. `tests/test_semantic_router.py` requires zero wrong matches, zero in-scope questions refused and zero out-of-scope questions accepted. Thresholds are in `semantic_router.py` and were tuned on that set; re-tune after changing model or examples.

## Next phase

Integrate an AI agent and UI only after the team agrees the above parameters, verifies repayment assumptions and designs an authenticated, visible human-review/consent flow. This repository does not have a customer UI, authentication, real credit file integration, actual consent or review workflow, GitHub remote, or full submission deliverables. Do not present conditional candidates as approved or safe under all scenarios.
