# CourseCraft Assignment Generator — Phase 3b Evidence & Samples Report

Generated from live Groq + PostgreSQL validation runs on **PEIT41T** (N=160), **PCIT15T** (N=160), and **AEC01T** (N=60).

---

## 1. BEFORE vs AFTER Tuple Fidelity Diagnosis (Unmodified Phase 3 vs Phase 3b)

### Summary Comparison

| Course | Cohort | Phase | Narrative Fidelity | Parameter Block | Similarity (med / p95 / max) | Workload Mode / Word Bounds | Calls (per student) | Elapsed (sec/student) | Overall Ready |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- | --- |
| **PEIT41T** | 160 | **BEFORE (Phase 3)** | 158/160 (2 dim misses) | n/a | 0.097 / 0.1671 / 0.6442 | `[2,2,2,2,2]` (1 outlier `[2,1,1,1,1]`) / 186–433w (med 316.0) | 118 (0.74/stu) | 244.71s (1.53s/stu) | `False` |
| **PEIT41T** | 160 | **AFTER (Phase 3b)** | 159/160 (1 dim misses) | 160/160 | 0.1077 / 0.1692 / 0.4985 | `[2, 2, 2, 2, 2]` (0 diff) / 246–518w (med 323.5) | 108 (0.675/stu) | 230.23s (1.439s/stu) | `False` |
| **PCIT15T** | 160 | **BEFORE (Phase 3)** | 151/160 (12 dim misses) | n/a | 0.1008 / 0.1559 / 0.6341 | `[2,2,2,2,2]` (0 diff) / 216–471w (med 271.0) | 82 (0.51/stu) | 192.40s (1.20s/stu) | `False` |
| **PCIT15T** | 160 | **AFTER (Phase 3b)** | 160/160 (0 dim misses) | 160/160 | 0.1194 / 0.1758 / 0.4604 | `[2, 2, 2, 2, 2]` (0 diff) / 257–411w (med 318.0) | 70 (0.438/stu) | 153.72s (0.961s/stu) | `True` |
| **AEC01T** | 60 | **AFTER (Phase 3b)** | 60/60 (0 dim misses) | 60/60 | 0.1102 / 0.1592 / 0.491 | `[2, 2, 2, 2, 2, 2]` (0 diff) / 303–459w (med 368.0) | 23 (0.383/stu) | 44.53s (0.742s/stu) | `True` |

### Root-Cause Counts (BEFORE vs AFTER)

- **PEIT41T BEFORE:** failures=2 | by_kind=`{'syllabus': 2}` | by_cause=`{'paraphrase': 2}`
- **PEIT41T AFTER:** failures=1 | by_kind=`{'syllabus': 1}` | by_cause=`{'paraphrase': 1}`
- **PCIT15T BEFORE:** failures=12 | by_kind=`{'syllabus': 6, 'llm': 6}` | by_cause=`{'paraphrase': 12}`
- **PCIT15T AFTER:** failures=0 | by_kind=`{}` | by_cause=`{}`

### Complete BEFORE Failing Items Table (Captured Before Code Fixes)

| Course | Student | Dimension | Dim Kind | Cause | Missing Value | Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| PEIT41T | Div 2 – Student 49 | Topic Cross-Link Pair | syllabus | paraphrase | `Semantic Analysis ↔ Neural Language Models and Sequence Learning` | You are a data scientist at a small fintech startup analysing Twitter sentiment to predict user churn. Using t |
| PEIT41T | Div 3 – Student 19 | Topic Cross-Link Pair | syllabus | paraphrase | `Foundations of NLP and Language Modelling ↔ Semantic Analysis` | You are a data scientist at a small startup that collects movie reviews from IMDB to build a lightweight trans |
| PCIT15T | Div 1 – Student 3 | Anchor Topic | syllabus | paraphrase | `Classification Algorithms` | A small e‑commerce startup wants to build a recommender system that predicts which products a user will buy ne |
| PCIT15T | Div 1 – Student 25 | Topic Cross-Link Pair | syllabus | paraphrase | `Classification Algorithms ↔ Ensemble Learning` | You are tasked with building an image‑recognition pipeline for autonomous vehicles, using a small proprietary  |
| PCIT15T | Div 1 – Student 47 | Application Domain | llm | paraphrase | `Natural Language Sentiment Analysis` | You are a data scientist at a startup that wants to launch a sentiment‑analysis tool for short product reviews |
| PCIT15T | Div 1 – Student 54 | Topic Cross-Link Pair | syllabus | paraphrase | `Classification Algorithms ↔ Ensemble Learning` | You are a data scientist at a small e‑commerce startup tasked with building a recommender system for a niche p |
| PCIT15T | Div 1 – Student 57 | Application Domain | llm | paraphrase | `Natural Language Sentiment Analysis` | A regional e‑commerce platform wants to predict customer sentiment from product reviews while ensuring reprodu |
| PCIT15T | Div 2 – Student 5 | Anchor Topic | syllabus | paraphrase | `Classification Algorithms` | A small startup wants to build a sentiment‑aware chatbot that can quickly adapt to new product reviews. The te |
| PCIT15T | Div 2 – Student 5 | Application Domain | llm | paraphrase | `Natural Language Sentiment Analysis` | A small startup wants to build a sentiment‑aware chatbot that can quickly adapt to new product reviews. The te |
| PCIT15T | Div 2 – Student 25 | Topic Cross-Link Pair | syllabus | paraphrase | `Regression Models ↔ Classification Algorithms` | A regional e‑commerce platform wants to gauge customer sentiment from product reviews while also predicting re |
| PCIT15T | Div 2 – Student 25 | Application Domain | llm | paraphrase | `Natural Language Sentiment Analysis` | A regional e‑commerce platform wants to gauge customer sentiment from product reviews while also predicting re |
| PCIT15T | Div 3 – Student 35 | Technique Constraint | llm | paraphrase | `No deep learning libraries (e.g., TensorFlow, PyTorch) allowed` | You are a data scientist at a mid‑size e‑commerce firm tasked with building a sentiment analysis tool for prod |
| PCIT15T | Div 3 – Student 44 | Topic Cross-Link Pair | syllabus | paraphrase | `Regression Models ↔ Classification Algorithms` | You are a data scientist at a small startup that collects user reviews for a niche e‑commerce platform. Your g |
| PCIT15T | Div 3 – Student 44 | Application Domain | llm | paraphrase | `Natural Language Sentiment Analysis` | You are a data scientist at a small startup that collects user reviews for a niche e‑commerce platform. Your g |

### Residual AFTER Failing Items (Honest Live Report — Expect Empty if 160/160 Passed)

- **PEIT41T | Div 1 – Student 51** (`status=needs_attention`): dim=`Topic Cross-Link Pair` (syllabus), cause=`paraphrase`, missing=`Part-of-Speech Tagging ↔ Semantic Analysis`, excerpt=`You are tasked with building a lightweight NLP pipeline for a hospital’s electronic health record system. The dataset contains 5,000 to 10,0`

---

## 2. Why Phase 3 Showed `7.5h` Identically & Workload Equivalence Proxies

- **Root cause of `7.5h`:** In Phase 3, `_build_batch_content_prompt()` included a literal JSON schema example showing `"estimated_hours": 1.5` per task. Across 5 designed requirements (`5 × 1.5 = 7.5h`), the LLM echoed `1.5` verbatim on every task, making `min = median = max = 7.5h` an LLM artifact rather than an independent workload measurement.
- **Phase 3b Fix:** `estimated_hours` is reported solely as **informational telemetry** (`min / median / p95 / max`), while the hard `workload_equivalence` validator verifies **structural sub-question parity** (`sub_questions` counts per task match the batch mode), **personal word-count equivalence** (`±30%` around cohort median), **mark parity**, and **balanced difficulty tier sums**.

---

## 3. Retry Breakdown, Throughput & Cohort Time Projections (`N=160` and `N=1000`)

| Course | Cohort | Time | Sec / Student | Calls | Calls / Student | Retries | Retry Breakdown | Est. `N=160` | Est. `N=1000` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| **PEIT41T** | 160 | 230.23s | 1.439s | 108 | 0.675 | 82 | `{'groq_400_json_validate_failed': 0, 'groq_429_rate_limit': 0, 'malformed_json': 1, 'fidelity_repair': 54, 'schema_repair': 8, 'coherence_regeneration': 0, 'remediation': 19}` | ~230.2s (~3.8m) | ~1439.0s (~24.0m) |
| **PCIT15T** | 160 | 153.72s | 0.961s | 70 | 0.438 | 35 | `{'groq_400_json_validate_failed': 0, 'groq_429_rate_limit': 0, 'malformed_json': 1, 'fidelity_repair': 27, 'schema_repair': 0, 'coherence_regeneration': 0, 'remediation': 7}` | ~153.8s (~2.6m) | ~961.0s (~16.0m) |
| **AEC01T** | 60 | 44.53s | 0.742s | 23 | 0.383 | 9 | `{'groq_400_json_validate_failed': 0, 'groq_429_rate_limit': 0, 'malformed_json': 0, 'fidelity_repair': 6, 'schema_repair': 1, 'coherence_regeneration': 0, 'remediation': 2}` | ~118.7s (~2.0m) | ~742.0s (~12.4m) |

---

## 4. Course Details — `PEIT41T` (Natural Language Processing, `N=160`, 15 marks)

- **Batch Status:** `assignments_partial` | **Counts:** `{'ready': 153, 'needs_attention': 7}`
- **Validator `overall_ready`:** `False` (`153/160 ready, 7 needs_attention, 0 failed`)

### Validation Checks Report

| Check | Severity | Status | Message |
| --- | --- | --- | --- |
| `schema_and_design_parity` | hard | **pass** | All 160/160 assignments have complete schema & exact design marks/rubric parity. |
| `tuple_fidelity` | hard | **fail** | Parameter block 160/160; Narrative fidelity 159/160 — failed: ['Div 1 – Student 51'] |
| `coherence` | hard | **pass** | All 160 tuple combinations passed technical coherence checks. |
| `content_uniqueness` | hard | **pass** | Personal text Jaccard: med=0.1077, p95=0.1692, max=0.4985 <= 0.5 (pair=['Div 2 – Student 2', 'Div 2 – Student 4']). |
| `workload_equivalence` | hard | **fail** | Workload/structure outlier(s): struct=[] words=['Div 1 – Student 20 (518 words vs [226.4, 420.6], median 323.5)', 'Div 1 – Student 56 (434 words vs [226.4, 420.6], median 323.5)', 'Div 2 – Student 20 (459 words vs [226.4, 420.6], median 323.5)'] (median=323.5w ±30%=[226.4, 420.6]). |
| `duration_feasibility` | warn | **pass** | Informational hour estimate min/med/p95/max=5.5/6.0/17.5/21.0h (budget ~16.0h). |
| `grounding_and_no_fabrication` | hard | **pass** | Zero fabricated URLs/DOIs/datasets, zero placeholders, and zero cross-student leaks. |

### Top-5 Most Similar Personal-Text Pairs (Threshold = 0.5)

Distribution across `12720` pairs: `median=0.1077`, `p95=0.1692`, `max=0.4985`.

| Rank | Pair | Jaccard | Excerpt A | Excerpt B |
| ---: | --- | ---: | --- | --- |
| 1 | `['Div 2 – Student 2', 'Div 2 – Student 4']` | 0.4985 | Your mission is to create a customer support chat assistant that focuses on "Part‑of‑Speech Tagging" while lin | Your task is to build a customer support chat system that uses "Parsing Techniques and Syntax Modelling" and c |
| 2 | `['Div 3 – Student 2', 'Div 3 – Student 4']` | 0.4861 | You are tasked with building a customer support chat assistant that must parse user queries, tag parts of spee | You are building a customer support chat assistant that translates and parses user queries. The system must wo |
| 3 | `['Div 1 – Student 58', 'Div 1 – Student 60']` | 0.4824 | Your project focuses on legal document summarisation using a dataset of 5,000 to 10,000 rows. The model must h | Your project extracts medical records using NLP. The dataset contains 5,000 to 10,000 rows, the model has 2 hi |
| 4 | `['Div 2 – Student 26', 'Div 2 – Student 28']` | 0.4761 | Your goal is to extract structured information from medical records using a lightweight NLP pipeline. The data | Your task is to build a medical record extraction system that processes under 5,000 rows, uses 2 hidden layers |
| 5 | `['Div 1 – Student 38', 'Div 1 – Student 40']` | 0.4369 | Your task is to develop a customer support chat assistant that operates on a 5,000 to 10,000 rows dataset. The | Your goal is to build a customer support chat assistant that processes under 5,000 rows of data. The system mu |

### 10 Randomly Sampled Students (`tuple | scenario[:150]`)

| Student | Status | Assigned Tuple | Scenario[:150] |
| --- | --- | --- | --- |
| `Div 1 – Student 27` | `ready` | Anchor Topic: Parsing Techniques and Syntax Modelling; Topic Cross-Link Pair: Foundations of NLP and Language Modelling ↔ Part-of-Speech Tagging; Dataset Size Constraint: 5,000 to 10,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: perplexity only; Application Domain: legal document summarisation | You will build a legal document summariser that emphasises parsing techniques. The work focuses on "Parsing Techniques and Syntax Modelling" and links |
| `Div 2 – Student 20` | `needs_attention` | Anchor Topic: NLP Applications; Topic Cross-Link Pair: Parsing Techniques and Syntax Modelling ↔ Neural Language Models and Sequence Learning; Dataset Size Constraint: 10,000 to 20,000 rows; Model Complexity Constraint: at most 1 hidden layer; Evaluation Metric Focus: F1 and BLEU; Application Domain: customer support chat | You are developing an NLP system for a customer support chat platform. The project must handle a multilingual corpus of 10,000 to 20,000 rows, use at  |
| `Div 1 – Student 60` | `ready` | Anchor Topic: NLP Applications; Topic Cross-Link Pair: Foundations of NLP and Language Modelling ↔ Semantic Analysis; Dataset Size Constraint: 5,000 to 10,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: BLEU and accuracy; Application Domain: medical record extraction | Your project extracts medical records using NLP. The dataset contains 5,000 to 10,000 rows, the model has 2 hidden layers, and evaluation focuses on B |
| `Div 2 – Student 39` | `ready` | Anchor Topic: NLP Applications; Topic Cross-Link Pair: Parsing Techniques and Syntax Modelling ↔ Part-of-Speech Tagging; Dataset Size Constraint: 10,000 to 20,000 rows; Model Complexity Constraint: at most 1 hidden layer; Evaluation Metric Focus: perplexity only; Application Domain: legal document summarisation | You are tasked with building a lightweight NLP pipeline for a legal document summarisation project. The dataset contains 10,000 to 20,000 rows of anno |
| `Div 2 – Student 7` | `ready` | Anchor Topic: Foundations of NLP and Language Modelling; Topic Cross-Link Pair: Foundations of NLP and Language Modelling ↔ Neural Language Models and Sequence Learning; Dataset Size Constraint: 5,000 to 10,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: perplexity only; Application Domain: medical record extraction | You are developing a medical record extraction system that relies on Foundations of NLP and Language Modelling, coupled with Neural Language Models an |
| `Div 3 – Student 44` | `ready` | Anchor Topic: Semantic Analysis; Topic Cross-Link Pair: Parsing Techniques and Syntax Modelling ↔ Part-of-Speech Tagging; Dataset Size Constraint: 5,000 to 10,000 rows; Model Complexity Constraint: at most 1 hidden layer; Evaluation Metric Focus: perplexity only; Application Domain: customer support chat | You must build a customer support chat analyzer that works on a dataset of "5,000 to 10,000 rows" using a model with "at most 1 hidden layer". The pro |
| `Div 2 – Student 2` | `ready` | Anchor Topic: Part-of-Speech Tagging; Topic Cross-Link Pair: Semantic Analysis ↔ Neural Language Models and Sequence Learning; Dataset Size Constraint: under 5,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: BLEU and accuracy; Application Domain: customer support chat | Your mission is to create a customer support chat assistant that focuses on "Part‑of‑Speech Tagging" while linking "Semantic Analysis ↔ Neural Languag |
| `Div 1 – Student 11` | `ready` | Anchor Topic: Neural Language Models and Sequence Learning; Topic Cross-Link Pair: Parsing Techniques and Syntax Modelling ↔ Neural Language Models and Sequence Learning; Dataset Size Constraint: 5,000 to 10,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: F1 and BLEU; Application Domain: medical record extraction | You are extracting structured information from medical records. The dataset contains "5,000 to 10,000 rows" and the neural architecture is limited to  |
| `Div 3 – Student 10` | `ready` | Anchor Topic: Foundations of NLP and Language Modelling; Topic Cross-Link Pair: Semantic Analysis ↔ NLP Applications; Dataset Size Constraint: 10,000 to 20,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: BLEU and accuracy; Application Domain: legal document summarisation | You are tasked with building a legal document summarisation system that must process 10,000 to 20,000 rows of multilingual text. Your solution should  |
| `Div 2 – Student 26` | `ready` | Anchor Topic: NLP Applications; Topic Cross-Link Pair: Part-of-Speech Tagging ↔ Semantic Analysis; Dataset Size Constraint: under 5,000 rows; Model Complexity Constraint: 2 hidden layers; Evaluation Metric Focus: perplexity only; Application Domain: medical record extraction | Your goal is to extract structured information from medical records using a lightweight NLP pipeline. The dataset is under 5,000 rows, the model must  |

### 3 Complete Personalised Student Assignments

#### `Div 1 – Student 1` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Parsing Techniques and Syntax Modelling`
- **Topic Cross-Link Pair:** `Parsing Techniques and Syntax Modelling ↔ NLP Applications`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `perplexity only`
- **Application Domain:** `customer support chat`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Parsing Techniques and Syntax Modelling`
- **Topic Cross-Link Pair:** `Parsing Techniques and Syntax Modelling ↔ NLP Applications`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `perplexity only`
- **Application Domain:** `customer support chat`

**Scenario:**

> You are building a lightweight NLP pipeline for a customer support chat system that must process less than 5,000 rows of dialogue, use only 2 hidden layers, and report perplexity only. The project focuses on Parsing Techniques and Syntax Modelling and its cross‑link to NLP Applications, ensuring the solution is tailored to the customer support chat domain.

**Tasks:**
1. **Morphological Pre‑processing Pipeline** (3 marks, est. 2.5h, COs: CO1, CO3)
   - Design a tokenization, stemming, and lemmatization pipeline for the chat dataset, evaluate its impact on POS tagging accuracy, and document how the pipeline respects the under 5,000 rows constraint.
   - Sub-question 1.1: Which tokenization strategy best handles informal chat language?
   - Sub-question 1.2: How does stemming versus lemmatization affect downstream POS tagging?
2. **Constituency Parsing Implementation** (3 marks, est. 3.0h, COs: CO2)
   - Implement a CYK parser for a provided context‑free grammar, generate constituency parse trees for the chat sentences, and analyze how Parsing Techniques and Syntax Modelling improves intent extraction in customer support chat.
   - Sub-question 2.1: What modifications to the grammar are needed for chat‑specific tokens?
   - Sub-question 2.2: How does parse tree depth correlate with intent accuracy?
3. **Statistical POS Tagger** (3 marks, est. 2.0h, COs: CO3)
   - Build a hidden‑markov model POS tagger trained on the chat corpus, report tagging accuracy on a held‑out test set, and compare results with the morphological pipeline.
   - Sub-question 3.1: Which emission and transition probabilities yield the highest accuracy?
   - Sub-question 3.2: How does the tagger perform on ambiguous customer queries?
4. **Word‑Sense Disambiguation Demo** (3 marks, est. 1.5h, COs: CO4)
   - Apply a Lesk‑style knowledge‑based WSD algorithm to disambiguate ambiguous words in a short customer support paragraph, evaluate precision against a gold standard, and discuss its relevance to Parsing Techniques and Syntax Modelling ↔ NLP Applications.
   - Sub-question 4.1: Which sense inventory provides the best coverage for chat vocabulary?
   - Sub-question 4.2: How does WSD precision impact downstream intent classification?
5. **Neural Seq2Seq Model** (3 marks, est. 3.5h, COs: CO5, CO6)
   - Design and train a simple seq2seq model with attention to translate 10 English customer support sentences into French, ensuring the model uses only 2 hidden layers, and report the BLEU score while focusing on perplexity as the primary evaluation metric.
   - Sub-question 5.1: What attention mechanism best captures short‑form chat context?
   - Sub-question 5.2: How does perplexity correlate with BLEU in this limited dataset?

**Individual Deliverables / Checks:**
- Use only 2 hidden layers across all neural components.
- Maintain dataset size under 5,000 rows.
- Report perplexity as the sole evaluation metric for language modelling tasks.
- Ensure all NLP components are tailored to the customer support chat domain.
- Document how Parsing Techniques and Syntax Modelling ↔ NLP Applications guide design choices.

**Common Deliverables:** Python notebook with code, visualizations, and a brief report (≤2 pages)

#### `Div 2 – Student 28` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Foundations of NLP and Language Modelling`
- **Topic Cross-Link Pair:** `Foundations of NLP and Language Modelling ↔ Part-of-Speech Tagging`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `BLEU and accuracy`
- **Application Domain:** `medical record extraction`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Foundations of NLP and Language Modelling`
- **Topic Cross-Link Pair:** `Foundations of NLP and Language Modelling ↔ Part-of-Speech Tagging`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `BLEU and accuracy`
- **Application Domain:** `medical record extraction`

**Scenario:**

> Your task is to build a medical record extraction system that processes under 5,000 rows, uses 2 hidden layers, and evaluates with BLEU and accuracy. The project must incorporate Foundations of NLP and Language Modelling ↔ Part‑of‑Speech Tagging, and focus on medical record extraction.

**Tasks:**
1. **Morphological Pre‑processing Pipeline** (3 marks, est. 1.2h, COs: CO1, CO3)
   - Develop a tokenization, stemming, and lemmatization pipeline for the under 5,000 rows medical dataset, then assess its effect on downstream Part‑of‑Speech Tagging accuracy and BLEU.
   - Sub-question 1.1: Which stemming algorithm best preserves medical terminology?
   - Sub-question 1.2: How does lemmatization influence BLEU?
2. **Constituency Parsing Implementation** (3 marks, est. 1.2h, COs: CO2)
   - Implement a CYK parser for the given CFG, generate parse trees for medical sentences, and analyze how parsing accuracy impacts BLEU and accuracy.
   - Sub-question 2.1: Which CFG productions are most error‑prone?
   - Sub-question 2.2: What is the relationship between parse tree coverage and BLEU?
3. **Statistical POS Tagger** (3 marks, est. 1.2h, COs: CO3)
   - Build a hidden‑markov model POS tagger trained on the under 5,000 rows corpus, evaluate tagging accuracy, and report BLEU and accuracy for the extraction task.
   - Sub-question 3.1: Which transition smoothing technique yields lowest error?
   - Sub-question 3.2: How does tag set size affect BLEU?
4. **Word‑Sense Disambiguation Demo** (3 marks, est. 1.2h, COs: CO4)
   - Apply Lesk to disambiguate ambiguous medical terms in a short paragraph, evaluate precision against a gold standard, and discuss its effect on BLEU and accuracy.
   - Sub-question 4.1: Which medical term has the lowest WSD precision?
   - Sub-question 4.2: How does WSD precision correlate with BLEU?
5. **Neural Seq2Seq Model** (3 marks, est. 1.2h, COs: CO5, CO6)
   - Design and train a simple seq2seq model with attention to translate 10 English medical sentences into French, ensuring 2 hidden layers, and report BLEU and accuracy for the extraction domain.
   - Sub-question 5.1: Which attention variant best reduces error?
   - Sub-question 5.2: How does hidden layer count influence accuracy?

**Individual Deliverables / Checks:**
- Dataset size must be under 5,000 rows.
- Model complexity limited to 2 hidden layers.
- Report BLEU and accuracy for all evaluation stages.
- Integrate Foundations of NLP and Language Modelling ↔ Part‑of‑Speech Tagging throughout.
- All verbatim phrases must appear in the final report.

**Common Deliverables:** Python notebook with code, visualizations, and a brief report (≤2 pages)

#### `Div 3 – Student 45` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Parsing Techniques and Syntax Modelling`
- **Topic Cross-Link Pair:** `Part-of-Speech Tagging ↔ NLP Applications`
- **Dataset Size Constraint:** `10,000 to 20,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `BLEU and accuracy`
- **Application Domain:** `legal document summarisation`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Parsing Techniques and Syntax Modelling`
- **Topic Cross-Link Pair:** `Part-of-Speech Tagging ↔ NLP Applications`
- **Dataset Size Constraint:** `10,000 to 20,000 rows`
- **Model Complexity Constraint:** `2 hidden layers`
- **Evaluation Metric Focus:** `BLEU and accuracy`
- **Application Domain:** `legal document summarisation`

**Scenario:**

> Your task is to create a summarisation tool for legal documents that processes "10,000 to 20,000 rows" with a model containing "2 hidden layers". The evaluation must cover "BLEU and accuracy" while connecting "Parsing Techniques and Syntax Modelling" to the cross‑link "Part‑of‑Speech Tagging ↔ NLP Applications".

**Tasks:**
1. **Morphological Pre‑processing Pipeline** (3 marks, est. 1.2h, COs: CO1, CO3)
   - Construct a tokenization, stemming, and lemmatization pipeline for legal texts, assessing its effect on POS tagging accuracy within the "Parsing Techniques and Syntax Modelling" context.
   - Sub-question 1.1: Which stemming algorithm handles legal terminology best?
   - Sub-question 1.2: How does lemmatization improve tagging accuracy?
2. **Constituency Parsing Implementation** (3 marks, est. 1.2h, COs: CO2)
   - Implement a CYK parser for a grammar designed for legal language, generating constituency parse trees and linking results to the "Part‑of‑Speech Tagging ↔ NLP Applications" cross‑link.
   - Sub-question 2.1: What non‑terminal symbols capture legal clause structures?
   - Sub-question 2.2: How does parsing accuracy influence summarisation quality?
3. **Statistical POS Tagger** (3 marks, est. 1.2h, COs: CO3)
   - Build an HMM POS tagger trained on the legal corpus, reporting tagging accuracy and its impact on summarisation, referencing the "Parsing Techniques and Syntax Modelling" module.
   - Sub-question 3.1: Which emission probabilities yield the highest accuracy?
   - Sub-question 3.2: How does tag ambiguity affect summarisation BLEU?
4. **Word‑Sense Disambiguation Demo** (3 marks, est. 1.2h, COs: CO4)
   - Apply the Lesk algorithm to disambiguate ambiguous legal terms in a paragraph, evaluating precision against a gold standard and tying results to the "Parsing Techniques and Syntax Modelling" framework.
   - Sub-question 4.1: Which sense inventory best captures legal meanings?
   - Sub-question 4.2: How does context size affect WSD precision?
5. **Neural Seq2Seq Model** (3 marks, est. 1.2h, COs: CO5, CO6)
   - Design and train a seq2seq model with attention to translate 10 English legal sentences into French, ensuring the architecture uses 2 hidden layers and reporting both BLEU and accuracy metrics.
   - Sub-question 5.1: What attention variant improves translation of legal clauses?
   - Sub-question 5.2: How does beam width affect BLEU and accuracy?

**Individual Deliverables / Checks:**
- Use a dataset between 10,000 and 20,000 rows.
- Implement a model with 2 hidden layers.
- Report BLEU and accuracy.
- Target legal document summarisation.
- Integrate the cross‑link "Part‑of‑Speech Tagging ↔ NLP Applications".

**Common Deliverables:** Python notebook with code, visualizations, and a brief report (≤2 pages)

---

## 4. Course Details — `PCIT15T` (Machine Learning, `N=160`, 15 marks)

- **Batch Status:** `assignments_ready` | **Counts:** `{'ready': 160}`
- **Validator `overall_ready`:** `True` (`Assignments ready`)

### Validation Checks Report

| Check | Severity | Status | Message |
| --- | --- | --- | --- |
| `schema_and_design_parity` | hard | **pass** | All 160/160 assignments have complete schema & exact design marks/rubric parity. |
| `tuple_fidelity` | hard | **pass** | Parameter block 160/160; Narrative fidelity passed 160/160. |
| `coherence` | hard | **pass** | All 160 tuple combinations passed technical coherence checks. |
| `content_uniqueness` | hard | **pass** | Personal text Jaccard: med=0.1194, p95=0.1758, max=0.4604 <= 0.5 (pair=['Div 3 – Student 3', 'Div 3 – Student 5']). |
| `workload_equivalence` | hard | **pass** | Structure identical (sub-questions=[2, 2, 2, 2, 2], deliverables=1); words min/med/p95/max=257/318.0/395/411 within ±30% [222.6, 413.4]; info hours=6.0/9.8/12.1/13.3h. |
| `duration_feasibility` | warn | **pass** | Informational hour estimate min/med/p95/max=6.0/9.8/12.1/13.3h (budget ~16.0h). |
| `grounding_and_no_fabrication` | hard | **pass** | Zero fabricated URLs/DOIs/datasets, zero placeholders, and zero cross-student leaks. |

### Top-5 Most Similar Personal-Text Pairs (Threshold = 0.5)

Distribution across `12720` pairs: `median=0.1194`, `p95=0.1758`, `max=0.4604`.

| Rank | Pair | Jaccard | Excerpt A | Excerpt B |
| ---: | --- | ---: | --- | --- |
| 1 | `['Div 3 – Student 3', 'Div 3 – Student 5']` | 0.4604 | You will analyse a sales forecasting dataset of 8,500 rows, anchored in Introduction to Machine Learning, whil | You will analyse a product recommendation dataset of 4,200 rows, anchored in Neural Networks & Evaluation, whi |
| 2 | `['Div 1 – Student 59', 'Div 1 – Student 60']` | 0.4564 | You are developing a recommendation engine for a streaming service with a user‑interaction dataset of 5,000 to | Your analytics team is evaluating a large sales dataset with over 10,000 rows. The assignment requires at leas |
| 3 | `['Div 3 – Student 35', 'Div 3 – Student 37']` | 0.4515 | You will design a predictive model for a large‑scale manufacturing dataset that contains over 10,000 rows. The | You will develop a predictive system for a large customer churn dataset that contains over 10,000 rows. The as |
| 4 | `['Div 2 – Student 14', 'Div 2 – Student 16']` | 0.4395 | You are developing a fraud detection system for a financial institution, using a dataset with between 5,000 an | You are designing a medical diagnosis assistant for a hospital, using a dataset with under 5,000 rows. The foc |
| 5 | `['Div 3 – Student 43', 'Div 3 – Student 45']` | 0.4349 | You are developing a fraud detection system for a financial institution that has amassed over 10,000 rows of t | You are designing a recommendation engine for a niche marketplace with a dataset of under 5,000 rows. The focu |

### 10 Randomly Sampled Students (`tuple | scenario[:150]`)

| Student | Status | Assigned Tuple | Scenario[:150] |
| --- | --- | --- | --- |
| `Div 1 – Student 27` | `ready` | Anchor Topic: Classification Algorithms; Topic Cross-Link Pair: Introduction to Machine Learning ↔ Neural Networks & Evaluation; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: at least 4 hidden layers; Evaluation Metric Focus: accuracy only; Feature Scaling Requirement: StandardScaler only | You are developing a fraud detection system for a banking client. The dataset contains over 10,000 rows of transaction records and you must build a mo |
| `Div 2 – Student 20` | `ready` | Anchor Topic: Ensemble Learning; Topic Cross-Link Pair: Regression Models ↔ Unsupervised Learning; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: exactly 3 hidden layers; Evaluation Metric Focus: accuracy and ROC-AUC; Feature Scaling Requirement: StandardScaler only | You are tasked with building a predictive system for a telecom company that has collected customer usage logs, churn indicators, and demographic data. |
| `Div 1 – Student 60` | `ready` | Anchor Topic: Ensemble Learning; Topic Cross-Link Pair: Introduction to Machine Learning ↔ Regression Models; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: at least 4 hidden layers; Evaluation Metric Focus: accuracy only; Feature Scaling Requirement: StandardScaler only | Your analytics team is evaluating a large sales dataset with over 10,000 rows. The assignment requires at least 4 hidden layers, StandardScaler only,  |
| `Div 2 – Student 39` | `ready` | Anchor Topic: Introduction to Machine Learning; Topic Cross-Link Pair: Regression Models ↔ Unsupervised Learning; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: at least 4 hidden layers; Evaluation Metric Focus: accuracy only; Feature Scaling Requirement: StandardScaler only | You are tasked with building a predictive system for a telecom operator that has collected more than 10,000 rows of customer usage data. The project m |
| `Div 2 – Student 7` | `ready` | Anchor Topic: Regression Models; Topic Cross-Link Pair: Introduction to Machine Learning ↔ Unsupervised Learning; Dataset Size Constraint: between 5,000 and 10,000 rows; Model Complexity Constraint: at least 4 hidden layers; Evaluation Metric Focus: accuracy and ROC-AUC; Feature Scaling Requirement: StandardScaler only | You are developing a medical diagnosis model on a dataset with between 5,000 and 10,000 rows. The project must link Regression Models with Introductio |
| `Div 3 – Student 44` | `ready` | Anchor Topic: Ensemble Learning; Topic Cross-Link Pair: Regression Models ↔ Neural Networks & Evaluation; Dataset Size Constraint: under 5,000 rows; Model Complexity Constraint: at most 2 hidden layers; Evaluation Metric Focus: accuracy, ROC-AUC, and F1-score; Feature Scaling Requirement: Custom scaling pipeline | You are tasked with predicting crop yields from a small agricultural survey (under 5,000 rows). The assignment centers on Ensemble Learning while link |
| `Div 2 – Student 2` | `ready` | Anchor Topic: Classification Algorithms; Topic Cross-Link Pair: Ensemble Learning ↔ Neural Networks & Evaluation; Dataset Size Constraint: under 5,000 rows; Model Complexity Constraint: exactly 3 hidden layers; Evaluation Metric Focus: accuracy and ROC-AUC; Feature Scaling Requirement: Custom scaling pipeline | You are developing a fraud detection tool for a financial institution with under 5,000 rows of transaction records. The project focuses on Classificat |
| `Div 1 – Student 11` | `ready` | Anchor Topic: Introduction to Machine Learning; Topic Cross-Link Pair: Classification Algorithms ↔ Neural Networks & Evaluation; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: at most 2 hidden layers; Evaluation Metric Focus: accuracy and ROC-AUC; Feature Scaling Requirement: RobustScaler or MinMaxScaler | Your project involves a healthcare patient dataset with over 10,000 rows. You must use a "RobustScaler or MinMaxScaler", keep neural networks to at mo |
| `Div 3 – Student 10` | `ready` | Anchor Topic: Classification Algorithms; Topic Cross-Link Pair: Ensemble Learning ↔ Neural Networks & Evaluation; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: at least 4 hidden layers; Evaluation Metric Focus: accuracy only; Feature Scaling Requirement: StandardScaler only | You are tasked with building a high‑volume customer churn prediction system for a telecom provider. The dataset contains over 10,000 rows of customer  |
| `Div 2 – Student 26` | `ready` | Anchor Topic: Unsupervised Learning; Topic Cross-Link Pair: Ensemble Learning ↔ Unsupervised Learning; Dataset Size Constraint: over 10,000 rows; Model Complexity Constraint: exactly 3 hidden layers; Evaluation Metric Focus: accuracy only; Feature Scaling Requirement: RobustScaler or MinMaxScaler | You are a data scientist at a regional health authority tasked with analysing a patient‑record dataset containing over 10,000 rows. The goal is to unc |

### 3 Complete Personalised Student Assignments

#### `Div 1 – Student 1` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Ensemble Learning`
- **Topic Cross-Link Pair:** `Ensemble Learning ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `over 10,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy and ROC-AUC`
- **Feature Scaling Requirement:** `StandardScaler only`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Ensemble Learning`
- **Topic Cross-Link Pair:** `Ensemble Learning ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `over 10,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy and ROC-AUC`
- **Feature Scaling Requirement:** `StandardScaler only`

**Scenario:**

> You are tasked with building an ensemble‑based predictive system for a financial risk dataset containing over 10,000 rows. Your model must use exactly 3 hidden layers, evaluate accuracy and ROC‑AUC, and rely solely on StandardScaler for feature scaling. The project bridges Ensemble Learning and Neural Networks & Evaluation, demanding a balanced approach to bias‑variance and feature importance.

**Tasks:**
1. **Conceptual Overview** (3 marks, est. 1.5h, COs: CO1, CO6)
   - Write a concise summary explaining supervised/unsupervised learning, bias‑variance tradeoff, and feature scaling, explicitly referencing Ensemble Learning ↔ Neural Networks & Evaluation.
   - Sub-question 1.1: How does bias‑variance affect ensemble models?
   - Sub-question 1.2: Why is StandardScaler chosen over other scalers?
2. **Regression Implementation** (3 marks, est. 2.0h, COs: CO2)
   - Implement linear regression with gradient descent and ridge regularization on the risk dataset, ensuring the model uses exactly 3 hidden layers and reports training loss curves.
   - Sub-question 2.1: What learning rate schedule yields stable convergence?
   - Sub-question 2.2: How does ridge penalty influence overfitting?
3. **Classification Model** (3 marks, est. 2.5h, COs: CO3)
   - Build a decision tree and an SVM classifier, compare their accuracy and ROC‑AUC, and discuss how Ensemble Learning ↔ Neural Networks & Evaluation informs your choice.
   - Sub-question 3.1: Which kernel gives the best ROC‑AUC?
   - Sub-question 3.2: How does tree depth affect accuracy?
4. **Ensemble Analysis** (3 marks, est. 3.0h, COs: CO4)
   - Apply random forest and AdaBoost to the same dataset, analyze feature importance, and discuss trade‑offs in complexity and overfitting, referencing Ensemble Learning ↔ Neural Networks & Evaluation.
   - Sub-question 4.1: Which ensemble achieves higher accuracy?
   - Sub-question 4.2: How does feature importance differ between models?
5. **Unsupervised Clustering & PCA** (3 marks, est. 2.0h, COs: CO5)
   - Perform K‑Means, DBSCAN, and hierarchical clustering, then reduce dimensionality with PCA; evaluate cluster coherence using silhouette score, ensuring the dataset size constraint of over 10,000 rows is respected.
   - Sub-question 5.1: What epsilon value best captures clusters in DBSCAN?
   - Sub-question 5.2: How does PCA variance explain cluster separation?

**Individual Deliverables / Checks:**
- Use a dataset with >10,000 rows and numeric features only.
- Apply StandardScaler exclusively for preprocessing.
- Maintain exactly 3 hidden layers in all neural components.
- Report both accuracy and ROC‑AUC for every model.
- Document feature importance for ensemble models.

**Common Deliverables:** Python notebook (.ipynb) with code, plots, and markdown explanations

#### `Div 2 – Student 28` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Regression Models`
- **Topic Cross-Link Pair:** `Classification Algorithms ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `between 5,000 and 10,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy only`
- **Feature Scaling Requirement:** `Custom scaling pipeline`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Regression Models`
- **Topic Cross-Link Pair:** `Classification Algorithms ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `between 5,000 and 10,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy only`
- **Feature Scaling Requirement:** `Custom scaling pipeline`

**Scenario:**

> You are developing a fraud detection system using a financial transactions dataset with 8,200 rows. The assignment requires covering "Regression Models" and the cross‑link "Classification Algorithms ↔ Neural Networks & Evaluation". Follow the constraints of "between 5,000 and 10,000 rows", use "exactly 3 hidden layers", evaluate with "accuracy only", and implement a "Custom scaling pipeline".

**Tasks:**
1. **Conceptual Overview** (3 marks, est. 1.4h, COs: CO1, CO6)
   - Explain the role of supervised learning, unsupervised learning, bias‑variance tradeoff, and feature scaling in fraud detection.
   - Sub-question 1.1: How does bias‑variance tradeoff affect fraud detection accuracy?
   - Sub-question 1.2: Why is a custom scaling pipeline advantageous for this dataset?
2. **Regression Implementation** (3 marks, est. 2.0h, COs: CO2)
   - Implement linear regression with gradient descent and ridge regularization on the 8,200‑row dataset, then plot training loss curves.
   - Sub-question 2.1: What learning rate yields the smoothest loss curve?
   - Sub-question 2.2: How does ridge regularization influence coefficient magnitude?
3. **Classification Model** (3 marks, est. 2.7h, COs: CO3)
   - Train a decision tree and an SVM classifier, then compare their accuracy.
   - Sub-question 3.1: Which classifier achieves higher accuracy on imbalanced fraud data?
   - Sub-question 3.2: How does hyperparameter tuning affect accuracy?
4. **Ensemble Analysis** (3 marks, est. 3.3h, COs: CO4)
   - Apply random forest and AdaBoost, analyze feature importance, and discuss trade‑offs in complexity and overfitting.
   - Sub-question 4.1: Which ensemble method provides more stable feature importance?
   - Sub-question 4.2: How does the number of estimators influence overfitting?
5. **Unsupervised Clustering & PCA** (3 marks, est. 2.2h, COs: CO5)
   - Execute K‑Means, DBSCAN, and hierarchical clustering, then reduce dimensionality with PCA and evaluate cluster coherence.
   - Sub-question 5.1: Which clustering algorithm best identifies anomalous transaction groups?
   - Sub-question 5.2: How many principal components capture 90% of variance?

**Individual Deliverables / Checks:**
- Dataset size must be between 5,000 and 10,000 rows.
- Neural network must have exactly 3 hidden layers.
- Only accuracy is required for evaluation metrics.
- Implement a Custom scaling pipeline for all features.
- Include PCA dimensionality reduction in the clustering workflow.

**Common Deliverables:** Python notebook (.ipynb) with code, plots, and markdown explanations

#### `Div 3 – Student 45` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Introduction to Machine Learning`
- **Topic Cross-Link Pair:** `Ensemble Learning ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy, ROC-AUC, and F1-score`
- **Feature Scaling Requirement:** `RobustScaler or MinMaxScaler`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Introduction to Machine Learning`
- **Topic Cross-Link Pair:** `Ensemble Learning ↔ Neural Networks & Evaluation`
- **Dataset Size Constraint:** `under 5,000 rows`
- **Model Complexity Constraint:** `exactly 3 hidden layers`
- **Evaluation Metric Focus:** `accuracy, ROC-AUC, and F1-score`
- **Feature Scaling Requirement:** `RobustScaler or MinMaxScaler`

**Scenario:**

> You are designing a recommendation engine for a niche marketplace with a dataset of under 5,000 rows. The focus is on Introduction to Machine Learning while intertwining Ensemble Learning ↔ Neural Networks & Evaluation. The model should use exactly 3 hidden layers, apply RobustScaler or MinMaxScaler, and evaluate accuracy, ROC‑AUC, and F1‑score.

**Tasks:**
1. **Conceptual Overview** (3 marks, est. 1.4h, COs: CO1, CO6)
   - Summarize supervised versus unsupervised learning, bias‑variance tradeoff, and feature scaling, explicitly citing Introduction to Machine Learning and Ensemble Learning ↔ Neural Networks & Evaluation.
   - Sub-question 1.1: Why does bias‑variance tradeoff matter for a 3‑layer network?
   - Sub-question 1.2: How does RobustScaler affect ROC‑AUC?
2. **Regression Implementation** (3 marks, est. 2.0h, COs: CO2)
   - Implement linear regression with gradient descent and ridge regularization on the marketplace data (under 5,000 rows), using RobustScaler or MinMaxScaler, and plot training loss curves.
   - Sub-question 2.1: Which ridge coefficient yields the lowest validation error?
   - Sub-question 2.2: How does the learning rate influence convergence?
3. **Classification Model** (3 marks, est. 1.7h, COs: CO3)
   - Build a decision tree and an SVM classifier, compare accuracy, ROC‑AUC, and F1‑score, and discuss the impact of exactly 3 hidden layers in the neural network.
   - Sub-question 3.1: Which classifier best balances precision and recall?
   - Sub-question 3.2: How does kernel choice affect ROC‑AUC?
4. **Ensemble Analysis** (3 marks, est. 2.2h, COs: CO4)
   - Apply random forest and AdaBoost to the marketplace data, analyze feature importance, and discuss trade‑offs in complexity and overfitting for Ensemble Learning.
   - Sub-question 4.1: Which ensemble captures the most nuanced user preferences?
   - Sub-question 4.2: How does ensemble depth influence overfitting?
5. **Unsupervised Clustering & PCA** (3 marks, est. 1.6h, COs: CO5)
   - Perform K‑Means, DBSCAN, and hierarchical clustering on the scaled data, then reduce dimensionality with PCA and evaluate cluster coherence for a dataset under 5,000 rows.
   - Sub-question 5.1: Which clustering method best segments users by purchase behavior?
   - Sub-question 5.2: How many principal components explain 90% variance?

**Individual Deliverables / Checks:**
- Use RobustScaler or MinMaxScaler for all preprocessing.
- Dataset must contain under 5,000 rows.
- Neural network must have exactly 3 hidden layers.
- Report accuracy, ROC‑AUC, and F1‑score.
- Maintain consistent train‑test split across all models.

**Common Deliverables:** Python notebook (.ipynb) with code, plots, and markdown explanations

---

## 4. Course Details — `AEC01T` (Effective Communication, `N=60`, 15 marks)

- **Batch Status:** `assignments_ready` | **Counts:** `{'ready': 60}`
- **Validator `overall_ready`:** `True` (`Assignments ready`)

### Validation Checks Report

| Check | Severity | Status | Message |
| --- | --- | --- | --- |
| `schema_and_design_parity` | hard | **pass** | All 60/60 assignments have complete schema & exact design marks/rubric parity. |
| `tuple_fidelity` | hard | **pass** | Parameter block 60/60; Narrative fidelity passed 60/60. |
| `coherence` | hard | **pass** | All 60 tuple combinations passed technical coherence checks. |
| `content_uniqueness` | hard | **pass** | Personal text Jaccard: med=0.1102, p95=0.1592, max=0.491 <= 0.5 (pair=['Div 1 – Student 26', 'Div 1 – Student 28']). |
| `workload_equivalence` | hard | **pass** | Structure identical (sub-questions=[2, 2, 2, 2, 2, 2], deliverables=6); words min/med/p95/max=303/368.0/434/459 within ±30% [257.6, 478.4]; info hours=6.7/8.2/10.0/12.7h. |
| `duration_feasibility` | warn | **pass** | Informational hour estimate min/med/p95/max=6.7/8.2/10.0/12.7h (budget ~16.0h). |
| `grounding_and_no_fabrication` | hard | **pass** | Zero fabricated URLs/DOIs/datasets, zero placeholders, and zero cross-student leaks. |

### Top-5 Most Similar Personal-Text Pairs (Threshold = 0.5)

Distribution across `1770` pairs: `median=0.1102`, `p95=0.1592`, `max=0.491`.

| Rank | Pair | Jaccard | Excerpt A | Excerpt B |
| ---: | --- | ---: | --- | --- |
| 1 | `['Div 1 – Student 26', 'Div 1 – Student 28']` | 0.491 | Your Tech Startup’s advanced algorithmic explanation must weave Listening & Speaking with Fundamentals of Comm | Your FinTech Service’s mid‑level technical feature must showcase Presentation Skills intertwined with Presenta |
| 2 | `['Div 1 – Student 1', 'Div 1 – Student 4']` | 0.4004 | Your Green Energy Initiative is preparing a launch event. The team must showcase how Listening & Speaking skil | Your FinTech Service is preparing a basic product overview for a client briefing. The project must integrate L |
| 3 | `['Div 1 – Student 5', 'Div 1 – Student 8']` | 0.3238 | Your Green Energy Initiative startup is launching a new solar‑panel monitoring app. The team must showcase how | Your Green Energy Initiative is preparing a pitch deck for investors. The presentation must weave "Communicati |
| 4 | `['Div 2 – Student 4', 'Div 2 – Student 6']` | 0.3035 | Your FinTech Service is launching a new algorithmic feature. The communication plan must cover English Usage,  | Your E‑Learning Platform is launching an advanced algorithmic feature. The communication plan must incorporate |
| 5 | `['Div 2 – Student 23', 'Div 2 – Student 25']` | 0.3026 | Your healthcare innovation startup is preparing a launch event. The team must showcase a basic product overvie | Your healthcare innovation startup is preparing an advanced algorithmic explanation for a product launch. The  |

### 10 Randomly Sampled Students (`tuple | scenario[:150]`)

| Student | Status | Assigned Tuple | Scenario[:150] |
| --- | --- | --- | --- |
| `Div 2 – Student 11` | `ready` | Anchor Topic: Listening & Speaking; Topic Cross-Link Pair: English Usage ↔ Presentation Skills; Application Domain: FinTech Service; Content Complexity: Mid-level technical feature; Presentation Tool: Prezi; Infographic Style: Flat design | Your FinTech Service is launching a new Mid‑level technical feature that requires clear internal communication and persuasive investor outreach. You m |
| `Div 2 – Student 17` | `ready` | Anchor Topic: Presentation Skills; Topic Cross-Link Pair: Listening & Speaking ↔ Comprehension & Summarization; Application Domain: Tech Startup; Content Complexity: Basic product overview; Presentation Tool: Prezi; Infographic Style: Data-rich charts | Your Tech Startup is presenting a new product overview. The assignment blends Presentation Skills with Listening & Speaking ↔ Comprehension & Summariz |
| `Div 1 – Student 18` | `ready` | Anchor Topic: Comprehension & Summarization; Topic Cross-Link Pair: English Usage ↔ Communication Strategies for the Virtual Age; Application Domain: Green Energy Initiative; Content Complexity: Basic product overview; Presentation Tool: Keynote; Infographic Style: Flat design | Your green energy startup is preparing a product overview for a new solar‑powered charger. The task is to blend Comprehension & Summarization, English |
| `Div 2 – Student 8` | `ready` | Anchor Topic: English Usage; Topic Cross-Link Pair: English Usage ↔ Presentation Skills; Application Domain: E-Learning Platform; Content Complexity: Basic product overview; Presentation Tool: Google Slides; Infographic Style: Data-rich charts | Your E‑Learning Platform, offering a Basic product overview, needs a polished communication toolkit. You must weave the "English Usage" theme and the  |
| `Div 1 – Student 14` | `ready` | Anchor Topic: English Usage; Topic Cross-Link Pair: Fundamentals of Communication ↔ Listening & Speaking; Application Domain: Green Energy Initiative; Content Complexity: Basic product overview; Presentation Tool: Google Slides; Infographic Style: Data-rich charts | Your Green Energy Initiative is preparing to launch a new solar panel line. The team must refine its internal communication, craft a customer support  |
| `Div 2 – Student 5` | `ready` | Anchor Topic: Fundamentals of Communication; Topic Cross-Link Pair: Fundamentals of Communication ↔ Listening & Speaking; Application Domain: Healthcare Innovation; Content Complexity: Basic product overview; Presentation Tool: Keynote; Infographic Style: Data-rich charts | Your Healthcare Innovation startup needs a clear overview of its product. The communication plan must weave Fundamentals of Communication, Fundamental |
| `Div 1 – Student 29` | `ready` | Anchor Topic: Listening & Speaking; Topic Cross-Link Pair: Listening & Speaking ↔ Communication Strategies for the Virtual Age; Application Domain: Healthcare Innovation; Content Complexity: Advanced algorithmic explanation; Presentation Tool: Prezi; Infographic Style: Flat design | Your healthcare innovation startup is preparing a launch for a new tele‑medicine platform. The team must align internal messaging and external outreac |
| `Div 2 – Student 3` | `ready` | Anchor Topic: Presentation Skills; Topic Cross-Link Pair: Listening & Speaking ↔ Communication Strategies for the Virtual Age; Application Domain: Healthcare Innovation; Content Complexity: Mid-level technical feature; Presentation Tool: Canva; Infographic Style: Illustrated icons | Your healthcare innovation startup is preparing a launch event. The team must showcase a mid‑level technical feature while ensuring clear communicatio |
| `Div 1 – Student 5` | `ready` | Anchor Topic: Communication Strategies for the Virtual Age; Topic Cross-Link Pair: Fundamentals of Communication ↔ Presentation Skills; Application Domain: Green Energy Initiative; Content Complexity: Advanced algorithmic explanation; Presentation Tool: PowerPoint; Infographic Style: Illustrated icons | Your Green Energy Initiative startup is launching a new solar‑panel monitoring app. The team must showcase how "Communication Strategies for the Virtu |
| `Div 2 – Student 15` | `ready` | Anchor Topic: Fundamentals of Communication; Topic Cross-Link Pair: Presentation Skills ↔ Comprehension & Summarization; Application Domain: Tech Startup; Content Complexity: Advanced algorithmic explanation; Presentation Tool: Google Slides; Infographic Style: Illustrated icons | Your Tech Startup is preparing to launch a new AI‑driven communication platform. The team must showcase how the Fundamentals of Communication underpin |

### 3 Complete Personalised Student Assignments

#### `Div 1 – Student 1` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Listening & Speaking`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ Communication Strategies for the Virtual Age`
- **Application Domain:** `Green Energy Initiative`
- **Content Complexity:** `Basic product overview`
- **Presentation Tool:** `Google Slides`
- **Infographic Style:** `Illustrated icons`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Listening & Speaking`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ Communication Strategies for the Virtual Age`
- **Application Domain:** `Green Energy Initiative`
- **Content Complexity:** `Basic product overview`
- **Presentation Tool:** `Google Slides`
- **Infographic Style:** `Illustrated icons`

**Scenario:**

> Your Green Energy Initiative is preparing a launch event. The team must showcase how Listening & Speaking skills will drive customer engagement, linking Fundamentals of Communication ↔ Communication Strategies for the Virtual Age. You need to craft a basic product overview that aligns with Google Slides and illustrated icons for the infographic.

**Tasks:**
1. **Communication Process Analysis** (3 marks, est. 1.5h, COs: CO1)
   - Diagram the communication process for the Green Energy Initiative, highlighting channels and barriers, and illustrate how Listening & Speaking supports the Fundamentals of Communication ↔ Communication Strategies for the Virtual Age.
   - Sub-question 1.1: What internal channels are most effective for team collaboration?
   - Sub-question 1.2: Which external barriers could hinder stakeholder understanding?
2. **Active Listening Strategy** (3 marks, est. 1.2h, COs: CO2)
   - Design a listening protocol for the customer support team of the Green Energy Initiative, incorporating at least three active listening techniques, and reference Listening & Speaking as the anchor topic.
   - Sub-question 2.1: How will you train staff to use paraphrasing?
   - Sub-question 2.2: What metrics will you use to assess listening effectiveness?
3. **Grammar & Punctuation Review** (3 marks, est. 1.0h, COs: CO3)
   - Edit a draft marketing email for the Green Energy Initiative, correcting grammatical errors, punctuation, and sentence structure, ensuring the email reflects the Basic product overview and uses Google Slides terminology where appropriate.
   - Sub-question 3.1: Identify any run‑on sentences in the draft.
   - Sub-question 3.2: Suggest alternative phrasing for clarity.
4. **Persuasive Presentation Design** (2 marks, est. 1.8h, COs: CO4)
   - Create a 5‑slide Google Slides presentation that pitches the Green Energy Initiative’s product to investors, weaving in Listening & Speaking and the cross‑link pair Fundamentals of Communication ↔ Communication Strategies for the Virtual Age.
   - Sub-question 4.1: Which visual hierarchy will best convey the product benefits?
   - Sub-question 4.2: How will you integrate speaker notes to support the pitch?
5. **Comprehension & Summarization** (2 marks, est. 1.3h, COs: CO5)
   - Summarize a 1,000‑word technical article on emerging communication technologies in 200 words, using a graphic organizer that reflects the Basic product overview and the cross‑link pair.
   - Sub-question 5.1: What are the three key takeaways?
   - Sub-question 5.2: How does the article relate to the Green Energy Initiative?
6. **Digital Infographic Creation** (2 marks, est. 1.4h, COs: CO6)
   - Produce an illustrated icons infographic that promotes the Green Energy Initiative’s product, incorporating at least three ICT tools and social media best practices, and referencing Listening & Speaking as the anchor topic.
   - Sub-question 6.1: Which icons best represent the product features?
   - Sub-question 6.2: How will you ensure the infographic is shareable on LinkedIn?

**Individual Deliverables / Checks:**
- Use Google Slides for all presentation tasks.
- Include illustrated icons in the infographic.
- Maintain a Basic product overview throughout.
- Reference the cross‑link pair Fundamentals of Communication ↔ Communication Strategies for the Virtual Age.
- Adhere to Listening & Speaking as the anchor theme.

**Common Deliverables:** Annotated communication diagram; Listening protocol document; Edited marketing email; Presentation file; Summary with graphic organizer; Infographic image

#### `Div 2 – Student 16` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `English Usage`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ English Usage`
- **Application Domain:** `Green Energy Initiative`
- **Content Complexity:** `Mid-level technical feature`
- **Presentation Tool:** `PowerPoint`
- **Infographic Style:** `Flat design`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `English Usage`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ English Usage`
- **Application Domain:** `Green Energy Initiative`
- **Content Complexity:** `Mid-level technical feature`
- **Presentation Tool:** `PowerPoint`
- **Infographic Style:** `Flat design`

**Scenario:**

> Your Green Energy Initiative is launching a new smart‑metering solution. The project must weave English Usage into the communication strategy, linking Fundamentals of Communication ↔ English Usage. The deliverables include a PowerPoint deck and a Flat design infographic, all tailored to a mid‑level technical feature.

**Tasks:**
1. **Communication Process Analysis** (3 marks, est. 1.4h, COs: CO1)
   - Identify and diagram the communication process for the smart‑metering system, highlighting channels and barriers, and applying Fundamentals of Communication principles.
   - Sub-question 1.1: Which stakeholders are involved in the communication loop?
   - Sub-question 1.2: What barrier could affect data transmission?
2. **Active Listening Strategy** (3 marks, est. 1.1h, COs: CO2)
   - Create a listening protocol for the customer support team that uses at least three active listening techniques, grounded in English Usage and the Green Energy Initiative context.
   - Sub-question 2.1: How will you handle technical jargon in conversations?
   - Sub-question 2.2: What technique ensures empathy with users?
3. **Grammar & Punctuation Review** (3 marks, est. 0.7h, COs: CO3)
   - Edit a draft marketing email for the smart‑metering product, correcting grammatical errors, punctuation, and sentence structure while preserving the tone of a Green Energy Initiative announcement.
   - Sub-question 3.1: Identify any misplaced commas.
   - Sub-question 3.2: Suggest a more formal alternative for the subject line.
4. **Persuasive Presentation Design** (2 marks, est. 2.2h, COs: CO4)
   - Develop a 5‑slide PowerPoint presentation that pitches the smart‑metering solution to investors, integrating Fundamentals of Communication and English Usage.
   - Sub-question 4.1: Which slide should explain the technical feature?
   - Sub-question 4.2: How will you use visuals to support the narrative?
5. **Comprehension & Summarization** (2 marks, est. 1.0h, COs: CO5)
   - Summarize a 1,000‑word article on emerging communication technologies in 200 words, using a graphic organizer that aligns with Fundamentals of Communication ↔ English Usage.
   - Sub-question 5.1: What are the main points of the article?
   - Sub-question 5.2: How does it relate to the smart‑metering solution?
6. **Digital Infographic Creation** (2 marks, est. 1.4h, COs: CO6)
   - Create an infographic that promotes the smart‑metering product, incorporating at least three ICT tools and social media best practices, using Flat design.
   - Sub-question 6.1: Which ICT tool best showcases energy savings?
   - Sub-question 6.2: What social media platform will you target?

**Individual Deliverables / Checks:**
- Apply English Usage throughout all written materials.
- Link Fundamentals of Communication ↔ English Usage in every task.
- Highlight the mid‑level technical feature in visuals.
- Use PowerPoint for the investor deck.
- Design the infographic with Flat design.

**Common Deliverables:** Annotated communication diagram; Listening protocol document; Edited marketing email; Presentation file; Summary with graphic organizer; Infographic image

#### `Div 2 – Student 30` (`status=ready`)

**Assigned Tuple (`tuple_json`):**
- **Anchor Topic:** `Fundamentals of Communication`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ Presentation Skills`
- **Application Domain:** `FinTech Service`
- **Content Complexity:** `Basic product overview`
- **Presentation Tool:** `Prezi`
- **Infographic Style:** `Data-rich charts`

**Your personalised parameters (Code-generated Block):**
- **Anchor Topic:** `Fundamentals of Communication`
- **Topic Cross-Link Pair:** `Fundamentals of Communication ↔ Presentation Skills`
- **Application Domain:** `FinTech Service`
- **Content Complexity:** `Basic product overview`
- **Presentation Tool:** `Prezi`
- **Infographic Style:** `Data-rich charts`

**Scenario:**

> Your FinTech service is launching a secure payment gateway. The project must weave the "Fundamentals of Communication" into the user flow, link "Fundamentals of Communication ↔ Presentation Skills" for stakeholder briefings, and provide a "Basic product overview" that emphasizes compliance. All materials should be produced in "Prezi" and use "Data‑rich charts" to illustrate transaction metrics.

**Tasks:**
1. **Communication Process Analysis** (3 marks, est. 2.4h, COs: CO1)
   - Diagram the communication process between users, merchants, and the gateway, showing how the "Fundamentals of Communication" reduce misunderstandings and how "Presentation Skills" help explain compliance to stakeholders.
   - Sub-question 1.1: Which communication steps are most critical for fraud detection?
   - Sub-question 1.2: How can the diagram highlight compliance checkpoints?
2. **Active Listening Strategy** (3 marks, est. 1.8h, COs: CO2)
   - Develop a listening protocol for the customer success team that incorporates three active listening techniques, referencing the "Fundamentals of Communication ↔ Presentation Skills" link.
   - Sub-question 2.1: Which techniques help uncover user pain points during onboarding?
   - Sub-question 2.2: How will the protocol integrate with the gateway’s support portal?
3. **Grammar & Punctuation Review** (3 marks, est. 1.4h, COs: CO3)
   - Edit a draft compliance briefing email, correcting grammatical errors, punctuation, and sentence structure while maintaining a formal, reassuring tone.
   - Sub-question 3.1: Which phrases could be misinterpreted by non‑technical stakeholders?
   - Sub-question 3.2: How can punctuation improve the clarity of regulatory requirements?
4. **Persuasive Presentation Design** (2 marks, est. 3.0h, COs: CO4)
   - Create a 5‑slide "Prezi" presentation that pitches the payment gateway to investors, embedding the "Basic product overview" and using "Data‑rich charts" to demonstrate transaction volume and security metrics.
   - Sub-question 4.1: Which charts best illustrate growth potential?
   - Sub-question 4.2: How can slide transitions emphasize the gateway’s scalability?
5. **Comprehension & Summarization** (2 marks, est. 1.6h, COs: CO5)
   - Summarize a 1,000‑word article on FinTech security trends in 200 words, using a graphic organizer that aligns with "Fundamentals of Communication ↔ Presentation Skills".
   - Sub-question 5.1: What are the main security challenges highlighted?
   - Sub-question 5.2: Which organizer format best captures the article’s structure?
6. **Digital Infographic Creation** (2 marks, est. 2.2h, COs: CO6)
   - Produce an infographic in "Prezi" that promotes the payment gateway, incorporating at least three ICT tools and social media best practices, and featuring "Data‑rich charts" to showcase transaction performance.
   - Sub-question 6.1: Which ICT tools support real‑time fraud monitoring?
   - Sub-question 6.2: How can the infographic be shared effectively on LinkedIn?

**Individual Deliverables / Checks:**
- All visuals must be created in "Prezi".
- Use "Data‑rich charts" in every slide and infographic.
- Embed the "Basic product overview" in the presentation and infographic.
- Apply the "Fundamentals of Communication ↔ Presentation Skills" framework in listening and summarization tasks.
- Maintain a formal tone suitable for FinTech stakeholders.

**Common Deliverables:** Annotated communication diagram; Listening protocol document; Edited marketing email; Presentation file; Summary with graphic organizer; Infographic image

---
