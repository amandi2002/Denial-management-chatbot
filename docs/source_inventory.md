# Source inventory

Generated 2026-12-18T00:46:12 by `python scripts/ingest_sources.py report --write` from the live index.
States: READY = validated documents indexed; MANUAL_REQUIRED = authorized manual upload needed; BLOCKED = license/access not
confirmed (automated ingestion disabled); FAILED / STALE / EMPTY as defined in CLAUDE.md §5.8.

| Source | Publisher | Role | License | Method | State | Docs | Chunks | Official structured rows | Effective range | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| [CMS-APPEAL](https://www.cms.gov/medicare/appeals-grievances/fee-for-service) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Appeal levels, reopening vs appeal, documentation. Not applicable to Medicare Advantage by default. |
| [CMS-ERA](https://www.cms.gov/priorities/key-initiatives/burden-reduction/administrative-simplification/transactions/health-care-payment-remittance-advice-electronic-funds-transfer) | CMS | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | ERA overview and standards guidance. |
| [CMS-IOM](https://www.cms.gov/medicare/regulations-guidance/manuals/internet-only-manuals-ioms) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Benefit Policy, NCD, Claims Processing and relevant Program Integrity chapters. |
| [CMS-MAC](https://www.cms.gov/medicare/coding-billing/medicare-administrative-contractors-macs/who-are-macs) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Map jurisdiction and claim type to the applicable MAC. |
| [CMS-MCD](https://www.cms.gov/medicare-coverage-database/downloads/downloads.aspx) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Include archived versions. LCDs are jurisdiction-specific; never apply nationally by default. |
| [CMS-MCD-API](https://api.coverage.cms.gov/) | CMS | governing_rule | unknown | api | **BLOCKED** | 0 | 0 | 0 | — | Inspect official API documentation and terms before enabling. No adapter enabled in MVP. |
| [CMS-MLN](https://www.cms.gov/training-education/medicare-learning-networkr-mln/resources-training/mln-matters-articles) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Educational summaries do not override controlling policy. |
| [CMS-NCCI](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Quarterly files; keep practitioner vs facility separate; retain history. Load with scripts/ingest_sources.py ncci-ptp / ncci-mue. |
| [CMS-NCCI-FAQ](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-faq-library) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Interpretation and limitations. |
| [CMS-NCCI-MANUAL](https://www.cms.gov/medicare/coding-billing/national-correct-coding-initiative-ncci-edits/medicare-ncci-policy-manual) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Specialty-specific coding-edit rationale. |
| [CORE-835](https://www.caqh.org/core) | CAQH CORE | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | CARC/RARC/CAGC combinations and business scenarios. Locate approved current/historical versions manually. |
| [CPT-AMA](https://www.ama-assn.org/practice-management/cpt/cpt-licensing-frequently-asked-questions-faqs) | American Medical Association | code_standard | blocked | none | **BLOCKED** | 0 | 0 | 0 | — | BLOCKED until a CPT license covering indexing, commercial deployment and AI use is confirmed. Do not ingest CPT descriptors. |
| [HCPCS](https://www.cms.gov/medicare/coding-billing/healthcare-common-procedure-system/quarterly-update) | CMS | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | HCPCS Level II public-use releases. |
| [ICD10-CDC](https://www.cdc.gov/nchs/icd/icd-10-cm/files.html) | CDC/NCHS | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Diagnosis code files, dates and guidelines. |
| [ICD10-CMS](https://www.cms.gov/medicare/coding-billing/icd-10-codes) | CMS | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Annual and mid-year releases; version-matched guidelines. |
| INTERNAL-SOP | Internal (organization) | internal_sop | manual | manual | **READY** | 2 | 9 | 0 | 2024-01-01 → 2024-01-01 | Workflow guidance only; not payer policy. Manual upload of approved documents. |
| [NOVITAS](https://www.novitas-solutions.com/) | Novitas Solutions | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Verify the actual jurisdiction before citing. |
| [X12-CARC](https://x12.org/codes/claim-adjustment-reason-codes) | X12 | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Versioned CARC records with effective/deactivation dates. Confirm permission for bulk storage, embeddings and commercial use before import. |
| [X12-OTHER](https://x12.org/codes) | X12 | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Claim adjustment group codes, claim status category/status codes. Do not conflate claim status codes with CARCs. |
| [X12-RARC](https://x12.org/codes/remittance-advice-remark-codes) | X12 | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | RARC records, alerts and effective/deactivation dates. Same permission gate as X12-CARC. |
| [X12-UPDATES](https://ecommerce.x12.org/code-updates) | X12 | code_standard | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Detect code set changes and superseded versions. |
| [AETNA-APPEALS](https://www.aetna.com/health-care-professionals/disputes-appeals.html) | Aetna | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [AETNA-CPB](https://www.aetna.com/health-care-professionals/clinical-policy-bulletins.html) | Aetna | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [BCBSTX-POLICIES](https://www.bcbstx.com/member/medical-policies) | Blue Cross Blue Shield of Texas | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Obtain the provider manual, reimbursement and appeal instructions for the actual product separately. |
| [CIGNA-APPEALS](https://www.cigna.com/health-care-providers/coverage-and-claims/appeals-disputes) | Cigna | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [CIGNA-POLICIES](https://www.cigna.com/health-care-providers/coverage-and-claims/policies) | Cigna | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [CMS-ASC](https://www.cms.gov/medicare/payment/prospective-payment-systems/ambulatory-surgical-center-asc/asc-payment-rates-addenda) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Date-specific ASC payment indicators and rates. |
| [CMS-OPPS](https://www.cms.gov/medicare/payment/prospective-payment-systems/hospital-outpatient) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | OPPS status indicators and packaging. |
| [CMS-PFS](https://www.cms.gov/medicare/physician-fee-schedule/search/overview) | CMS | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Reference indicators only; never infer commercial contract rates. |
| [HUMANA-APPEALS](https://provider.humana.com/coverage-claims/payment-integrity/reconsiderations-appeals) | Humana | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [HUMANA-GUIDELINES](https://provider.humana.com/patient-care/guidelines) | Humana | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — |  |
| [TMHP](https://www.tmhp.com/resources/provider-manuals/tmppm) | Texas Medicaid & Healthcare Partnership | governing_rule | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Managed care plan rules are separate sources. |
| [UHC-APPEALS](https://www.uhcprovider.com/en/claims-payments-billing/appeals.html) | UnitedHealthcare | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Product-specific administrative guides required. |
| [UHC-POLICIES](https://www.uhcprovider.com/en/policies-protocols.html) | UnitedHealthcare | plan_policy | unknown | manual | **BLOCKED** | 0 | 0 | 0 | — | Use the actual plan/product's policy set. |
| [WELLMED](https://eprg.wellmed.net/Account/Login) | WellMed | plan_policy | manual | manual | **MANUAL_REQUIRED** | 0 | 0 | 0 | — | Login-protected. Manual upload of authorized copies only. Never automate login or scraping. |
| SYN-DEMO | Synthetic fixtures (development only) | plan_policy | permitted | manual | **READY** | 9 | 22 | 0 | 2023-01-01 → 2027-03-01 | Fictional payers "Lone Star Synthetic Health" and "Gulf Coast Synthetic Care"; documents in data/sample/policies. Not real policy. |
| SYN-UNLICENSED | Synthetic fixtures (development only) | plan_policy | unknown | manual | **BLOCKED** | 1 | 1 | 0 | 2025-01-01 → 2025-01-01 | Used only to prove that documents with unconfirmed licenses are stored but never retrieved. |

**READY sources:** INTERNAL-SOP, SYN-DEMO. All of them contain synthetic or internal SOP fixtures only; no real payer, CMS or X12 content has been ingested.

Code tables: the CARC/RARC/group descriptions currently loaded are an UNVERIFIED development sample (`data/sample/code_records_dev_sample.csv`), labelled as such in every response.
