I have added a new knowledge base folder called
PCP and Lab Demo inside this existing repository.

First, inspect the START_HERE.txt, demo.py,
demo_ui.mjs and checks.py.

I want you to permanently integrate this knowledge base
into the existing chatbot architecture so that everything
works through the normal application startup.

## Business scope

Support two distinct billing workflows:

1. Family Medicine – Professional Billing
2. Laboratory Billing, including independent laboratories

Supported payers:

- BCBS Texas Commercial PPO
- UnitedHealthcare Commercial PPO
- Original Medicare

## New knowledge base

The supplied package contains:

- 14 original source documents
- 21 policy summaries
- 22 CPT and HCPCS codes
- 19 ICD-10-CM diagnosis codes
- 8 modifier examples
- 40 synthetic historical denial cases
- Policy references and retrieval test questions

## Implementation requirements

### 1. Knowledge ingestion

- Integrate the supplied policy summaries and source
  metadata into the existing RAG pipeline.
- Preserve payer, plan, jurisdiction, source URL,
  document version and page references.
- Use the original PDFs as supporting references.
- Prevent duplicate ingestion.
- Respect existing source validation and licensing controls.
- Make ingestion repeatable and incremental.

### 2. Structured data

Integrate the CPT, HCPCS, ICD-10-CM, modifiers,
CARC/RARC and previous fixes into the appropriate
structured database or existing lookup system.

Use deterministic lookups for exact codes.

Preserve synthetic labels on all sample historical cases.

### 3. Previous fixes retrieval

This is the main differentiating feature of the application.

Retrieve historical cases using:

- Payer
- Plan
- Billing workflow
- Billing setting
- CPT or HCPCS
- Diagnosis code
- Denial code
- Modifier and RARC when available

Display:

- Previous case ID
- Root cause
- Previous corrective action
- Documents reviewed
- Payment outcome
- Reason the case matched

Include successful and unsuccessful previous fixes.

Never invent historical cases, payment outcomes or
success percentages.

### 4. AI and RAG architecture

Continue using the existing local architecture:

- Ollama
- Qwen 3.5 4B
- BGE-M3 embeddings
- Qdrant
- Existing relational database
- FastAPI and React

Combine structured code lookup, keyword retrieval,
vector similarity search and historical case retrieval.

The LLM should receive the retrieved evidence and
generate a grounded response with citations.

Do not fine-tune the model for this implementation.

### 5. Chatbot response

Where applicable, structure answers into:

- Denial explanation
- Likely root cause
- Applicable payer policy
- CPT, DX and modifier review
- Similar previous fixes
- Recommended resolution
- Supporting documents
- Sources and references

Clearly distinguish official payer guidance,
internal guidance and synthetic historical examples.

Never recommend changing a diagnosis or adding a
modifier solely to obtain payment.

### 6. Frontend

Integrate the new capabilities into the existing UI.

Include:

- Family Medicine and Laboratory workflows
- Clickable policy citations
- Previous fixes cards
- Diagnosis and procedure information
- Successful, partially paid, upheld and pending outcomes
- Suggested interview demonstration questions

Keep the conversational interface natural.
Users should also be able to type free-text questions.

### 7. Testing

Run the existing tests and the supplied V4 checks.

Test all 40 historical cases and 19 diagnosis lookups.

Verify that:

- Different payers do not leak into each other's answers.
- Laboratory and PCP cases are correctly distinguished.
- Follow-up questions preserve relevant context.
- Unsupported questions do not produce invented policies.
- Live Ollama generation and embedding retrieval work.
- Existing application functionality remains operational.
