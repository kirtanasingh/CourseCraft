import sys
from pathlib import Path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

sys.stdout.reconfigure(encoding='utf-8')

from app.core.database import SessionLocal
from app.core.config import settings
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft
from app.services.reference_material_service import search_chunks
from app.services.question_paper_service import (
    generate_single_question_prompt,
    verify_question_candidate,
    _parse_json_object,
)
from app.agents.base import request_groq_completion

db = SessionLocal()
course_id = "ed7fb3ec-3672-4b61-959f-cbc97de06ca6"
draft = db.query(QuestionPaperWorkflowDraft).filter(QuestionPaperWorkflowDraft.course_id == course_id).first()

print("=" * 80)
print("HYPOTHESIS 1: RETRIEVAL NOT SCOPED (CURRENT STATE BEFORE FIX)")
print("=" * 80)

# Current query in question_paper.py
mat_query = db.query(ReferenceMaterial).filter(
    ReferenceMaterial.course_id == course_id,
    ReferenceMaterial.status.in_(["ready", "partial"]),
)
if draft.session_id:
    mat_query = mat_query.filter(ReferenceMaterial.session_id == draft.session_id)
materials = mat_query.all()

all_chunks = []
for m in materials:
    if m.chunks:
        for ch in m.chunks:
            ch_copy = dict(ch)
            ch_copy["session_id"] = m.session_id
            all_chunks.append(ch_copy)

print(f"Current Draft Session ID: {draft.session_id}")
print(f"Current Draft Uploaded Files: {draft.uploaded_files}")
print(f"Materials loaded into all_chunks: {len(materials)}")
for m in materials:
    print(f"  Material ID: {m.id} | Filename: {m.filename} | Status: {m.status} | Session: {m.session_id} | Chunks: {len(m.chunks or [])}")

print(f"Total chunks in all_chunks: {len(all_chunks)}")

# Search for Q1.A: Definition of Artificial Intelligence
slot = {
    "module_no": "1",
    "subtopic": "Definition of Artificial Intelligence",
    "co_mapped": "CO1",
    "bloom_level": "Understand",
    "archetype": "conceptual",
    "question_type": "Conceptual Explanation",
    "category": "General",
    "marks": 5,
    "question_number": 1,
    "sub_letter": "A",
}

chunks_tier1 = search_chunks(all_chunks, query_terms=[slot["subtopic"]], session_id=draft.session_id, top_k=4)
source_text1 = " ".join([c.get("text", "") for c in chunks_tier1]).strip()
print(f"\nTier 1 search result count: {len(chunks_tier1)}, text length: {len(source_text1)}")

chunks_tier2 = search_chunks(all_chunks, query_terms=[slot["subtopic"], f"Module {slot['module_no']}"], target_module=str(slot["module_no"]), session_id=draft.session_id, top_k=4)
source_text2 = " ".join([c.get("text", "") for c in chunks_tier2]).strip()
print(f"Tier 2 search result count: {len(chunks_tier2)}, text length: {len(source_text2)}")

chunks_tier3 = search_chunks(all_chunks, query_terms=[slot["subtopic"], "Artificial Intelligence"], session_id=draft.session_id, top_k=4)
source_text3 = " ".join([c.get("text", "") for c in chunks_tier3]).strip()
print(f"Tier 3 search result count: {len(chunks_tier3)}, text length: {len(source_text3)}")

print("\nRetrieved chunks for Q1.A:")
for idx, c in enumerate(chunks_tier2 or chunks_tier3):
    print(f"  Chunk {idx}: ID={c.get('chunk_id')} | File={c.get('filename')} | Page={c.get('page_or_slide')} | Topic={c.get('topic')} | Module={c.get('module')}")
    print(f"    Text snippet: {repr(c.get('text', ''))[:120]}")

print("\n" + "=" * 80)
print("HYPOTHESIS 2 & 3: MODEL OUTPUT & VERIFIER REJECTION")
print("=" * 80)

chosen_chunks = chunks_tier2 or chunks_tier3
prompt = generate_single_question_prompt(
    course_name="Artificial Intelligence",
    module_no=1,
    subtopic=slot["subtopic"],
    co_mapped=slot["co_mapped"],
    bloom_level=slot["bloom_level"],
    archetype=slot["archetype"],
    category=slot["category"],
    marks=slot["marks"],
    retrieved_chunks=chosen_chunks,
    existing_questions=[],
    question_type=slot["question_type"],
)

print(f"Model: {settings.GROQ_MODEL}")
print(f"Prompt length: {len(prompt)} chars")

try:
    response = request_groq_completion(
        model=settings.GROQ_MODEL,
        messages=[
            {"role": "system", "content": "You are a senior university examination committee member. You output only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        json_mode=True,
        temperature=0.0,
    )
    choice = response.choices[0]
    usage = response.usage
    message = choice.message
    content = message.content or ""
    reasoning = getattr(message, "reasoning", "") or getattr(message, "reasoning_content", "") or ""
    
    print(f"Finish Reason: {choice.finish_reason}")
    print(f"Prompt Tokens: {usage.prompt_tokens if usage else 'N/A'}")
    print(f"Completion Tokens: {usage.completion_tokens if usage else 'N/A'}")
    print(f"Max Completion Tokens Setting: {settings.GROQ_MAX_COMPLETION_TOKENS}")
    print(f"Content length: {len(content)}")
    print(f"Reasoning length: {len(reasoning)}")
    print(f"Raw Content: {repr(content)[:300]}")
    
    cand_data = _parse_json_object(content)
    cand_text = str(cand_data.get("question_text", "")).strip()
    print(f"Parsed cand_text: {repr(cand_text)}")
    
    v_res = verify_question_candidate(
        cand_text=cand_text,
        source_chunks=chosen_chunks,
        existing_questions=[],
        course_name="Artificial Intelligence",
        subtopic=slot["subtopic"],
    )
    print(f"Verifier result: {v_res}")
except Exception as e:
    print(f"Error calling Groq / Parsing: {e}")
