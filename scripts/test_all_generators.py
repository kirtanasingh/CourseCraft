import os
import sys
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))

from app.services.export_service import (
    generate_aap_docx,
    generate_handbook_docx,
    generate_detailed_syllabus_docx,
    generate_audit_docx,
    generate_question_paper_docx,
    generate_course_documents_bundle,
    get_missing_data_report,
)

FIXTURE_CONTEXT = {
    "course": {
        "course_name": "Text, Web & Social Media Analytics",
        "course_code": "IT41T",
        "semester": "VII",
        "academic_year": "2026-27",
        "program": "Information Technology",
        "department": "INFT",
        "faculty_list": "Prof. Neha Kudu, Dr. Santosh Tamboli",
        "prerequisites": "Basic Programming, Data Structures and Algorithms",
    },
    "course_objectives": {
        "cognitive": "Understand foundational concepts and algorithmic methods of text mining, web mining, and social media analytics.",
        "affective": "Appreciate real-world implications of opinion mining, sentiment analysis, and online data privacy.",
        "behavioural": "Design and implement scalable pipelines for text classification, web structure mining, and user behavior analytics."
    },
    "course_outcomes": [
        {"co_id": "CO1", "statement": "Understand core concepts, terminologies, and real-world applications of text mining and web mining.", "related_modules": "Module 1", "mapped_los": "1.1, 1.2, 1.3", "blooms_level": "Understand"},
        {"co_id": "CO2", "statement": "Apply text preprocessing, tokenization, stemming, lemmatization, and vector representations.", "related_modules": "Module 1, 2", "mapped_los": "1.2, 2.1, 2.2", "blooms_level": "Apply"},
        {"co_id": "CO3", "statement": "Implement appropriate text clustering and classification models using Naive Bayes and SVMs.", "related_modules": "Module 2", "mapped_los": "2.1, 2.2, 2.3", "blooms_level": "Apply/Analyze"},
        {"co_id": "CO4", "statement": "Analyze web link structures, page rankings, and web usage patterns using session analysis.", "related_modules": "Module 3", "mapped_los": "3.1, 3.2, 3.3", "blooms_level": "Analyze"},
        {"co_id": "CO5", "statement": "Extract social network graphs, centrality measures, and community structures.", "related_modules": "Module 4, 5", "mapped_los": "4.1, 5.1, 5.2", "blooms_level": "Analyze/Evaluate"},
        {"co_id": "CO6", "statement": "Develop opinion and sentiment mining models and detect spam and anomalous patterns in online reviews.", "related_modules": "Module 6", "mapped_los": "6.1, 6.2, 6.3", "blooms_level": "Create"},
    ],
    "co_po_mapping": [
        {"co_id": "CO1", "mappings": {"PO1": "10/45", "PO2": "1/45", "PO3": "-"}},
        {"co_id": "CO2", "mappings": {"PO1": "2/45", "PO2": "10/45", "PO3": "-"}},
        {"co_id": "CO3", "mappings": {"PO1": "5/45", "PO2": "10/45", "PO3": "5/45"}},
        {"co_id": "CO4", "mappings": {"PO1": "2/45", "PO2": "5/45", "PO3": "10/45"}},
        {"co_id": "CO5", "mappings": {"PO1": "-", "PO2": "5/45", "PO3": "10/45"}},
        {"co_id": "CO6", "mappings": {"PO1": "2/45", "PO2": "5/45", "PO3": "15/45"}},
    ],
    "co_pso_mapping": [
        {"co_id": "CO1", "mappings": {"PSO1": "11/45", "PSO2": "1/45", "PSO3": "-"}},
        {"co_id": "CO2", "mappings": {"PSO1": "12/45", "PSO2": "-", "PSO3": "-"}},
        {"co_id": "CO3", "mappings": {"PSO1": "11/45", "PSO2": "2/45", "PSO3": "-"}},
        {"co_id": "CO4", "mappings": {"PSO1": "8/45", "PSO2": "5/45", "PSO3": "-"}},
        {"co_id": "CO5", "mappings": {"PSO1": "10/45", "PSO2": "2/45", "PSO3": "-"}},
        {"co_id": "CO6", "mappings": {"PSO1": "9/45", "PSO2": "5/45", "PSO3": "2/45"}},
    ],
    "modules": [
        {"module_no": 1, "title": "Introduction to Text Mining & NLP", "hours": 4, "content": "Tokenization, stop words, stemming, lemmatization, vector space models."},
        {"module_no": 2, "title": "Text Clustering and Classification", "hours": 6, "content": "K-means, hierarchical clustering, Naive Bayes, Decision Trees, SVM."},
        {"module_no": 3, "title": "Web Structure and Usage Mining", "hours": 6, "content": "PageRank, HITS, Web scraping, log analysis, visitor session mining."},
        {"module_no": 4, "title": "Social Network Analytics & Graph Mining", "hours": 6, "content": "Centrality, PageRank on graphs, Community detection, modularity."},
        {"module_no": 5, "title": "Sentiment Analysis and Opinion Mining", "hours": 6, "content": "Lexicon approaches, aspect-based sentiment, review spam detection."},
        {"module_no": 6, "title": "Advanced Applications & Emerging Trends", "hours": 2, "content": "Deep learning for text, LLMs in industry, ethical considerations in analytics."},
    ],
    "research_papers": [
        {"paper_name": "Efficient Text Representation with Subword Embeddings", "authors": "Bojanowski et al.", "journal": "TACL", "problem_statement": "Fast text embedding without out-of-vocabulary loss"},
        {"paper_name": "Authoritative Sources in a Hyperlinked Environment", "authors": "J. Kleinberg", "journal": "JACM", "problem_statement": "HITS algorithm for web community identification"},
        {"paper_name": "The Anatomy of a Large-Scale Hypertextual Web Search Engine", "authors": "Brin & Page", "journal": "Computer Networks", "problem_statement": "PageRank algorithm foundations"},
        {"paper_name": "Opinion Mining and Sentiment Analysis", "authors": "Pang & Lee", "journal": "Foundations & Trends in IR", "problem_statement": "Comprehensive survey of sentiment architectures"},
        {"paper_name": "Community Structure in Large Networks", "authors": "Newman & Girvan", "journal": "Physical Review E", "problem_statement": "Hierarchical clustering using edge betweenness"},
    ],
    "textbooks": [
        {"title": "Data Mining: Concepts and Techniques", "authors": "Jiawei Han, Micheline Kamber", "publisher": "Morgan Kaufmann", "edition": "3rd Edition"},
        {"title": "Web Data Mining: Exploring Hyperlinks, Contents, and Usage Data", "authors": "Bing Liu", "publisher": "Springer", "edition": "2nd Edition"},
    ],
    "lab_practicals": [
        {"no": "1", "title": "Text Preprocessing & Tokenization using NLTK and spaCy"},
        {"no": "2", "title": "Named Entity Recognition and Part-of-Speech Tagging"},
        {"no": "3", "title": "Text Classification with Naive Bayes & Support Vector Machines"},
        {"no": "4", "title": "Web Page Crawling and Link Analysis with BeautifulSoup"},
        {"no": "5", "title": "Implementation of PageRank and HITS on Synthetic Web Graph"},
        {"no": "6", "title": "Social Network Analysis and Centrality Measures with NetworkX"},
    ],
    "lesson_plan": [
        {"week": "1", "lecture_no": "1", "module_no": "M1", "topic": "Course Overview, Text Mining Foundations", "co_mapped": "CO1", "bloom_level": "Understand"},
        {"week": "1", "lecture_no": "2", "module_no": "M1", "topic": "Text Preprocessing: Tokenization & Normalization", "co_mapped": "CO1", "bloom_level": "Apply"},
        {"week": "2", "lecture_no": "3", "module_no": "M1", "topic": "Stemming, Lemmatization, Stop Words Removal", "co_mapped": "CO2", "bloom_level": "Apply"},
        {"week": "2", "lecture_no": "4", "module_no": "M2", "topic": "Vector Space Representation (TF-IDF)", "co_mapped": "CO2", "bloom_level": "Apply"},
    ],
    "assignments": [
        {"no": "1", "title": "Text Classification on 20 Newsgroups Dataset", "co_mapped": "CO2", "bloom_level": "Apply"},
        {"no": "2", "title": "Web Usage Mining on Server Access Logs", "co_mapped": "CO4", "bloom_level": "Analyze"},
        {"no": "3", "title": "Sentiment Analysis on Movie/Product Reviews", "co_mapped": "CO6", "bloom_level": "Create"},
    ],
    "annexure": [
        {"lo": "1.1 Explain fundamental concepts of text mining", "criteria": "Differentiates IR, text mining, NLP tasks", "evaluated_in": "ISA, MSE"},
        {"lo": "2.1 Apply text classification models", "criteria": "Builds and evaluates Naive Bayes and SVM pipelines", "evaluated_in": "ISA, MSE, ESE"},
        {"lo": "3.1 Differentiate web mining categories", "criteria": "Distinguishes structure, content, and usage mining", "evaluated_in": "ISA, MSE, ESE"},
    ]
}

FIXTURE_PAPER = {
    "course_name": "Text, Web & Social Media Analytics",
    "course_code": "IT41T",
    "department": "INFT",
    "semester": "VII",
    "exam_type": "MSE-2",
    "exam_date": "05/10/2026",
    "duration": "45 min",
    "total_marks": 20,
    "questions": [
        {
            "id": "q1",
            "question_number": 1,
            "sub_letter": "A",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "An online shopping platform analyzes (i) links between its webpages, (ii) product descriptions and customer reviews, and (iii) users browsing and purchase history. Identify the type of Web Mining used in each case. Differentiate Web Structure Mining, Web Content Mining, and Web Usage Mining.",
            "module_no": "3",
            "co_mapped": "CO1",
            "bloom_level": "Analyze",
            "category": "30% From Assignments",
            "marks": 5,
        },
        {
            "id": "q2",
            "question_number": 1,
            "sub_letter": "B",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "Explain the use of Latent Semantic Indexing (LSI) in web search. Why is dimensionality reduction important in this context?",
            "module_no": "3",
            "co_mapped": "CO4",
            "bloom_level": "Analyze",
            "category": "40% Other than Assignments & Advanced",
            "marks": 5,
        },
        {
            "id": "q3",
            "question_number": 1,
            "sub_letter": "C",
            "choice_rule": "Solve any two (5 marks each)",
            "question_text": "An online learning platform observes that some students complete multiple video lessons in one visit while others return repeatedly. Analyze how Session Analysis and Visitor Analysis uncover these behaviors.",
            "module_no": "3",
            "co_mapped": "CO4",
            "bloom_level": "Apply",
            "category": "30% GATE / Thought Provoking",
            "marks": 5,
        },
        {
            "id": "q4",
            "question_number": 2,
            "sub_letter": "A",
            "choice_rule": "Solve any one (10 marks each)",
            "question_text": "A search engine observes that a newly created website has rapidly gained high ranking using artificial backlinks and hidden text. Analyze the spamming techniques used and propose detection mechanisms.",
            "module_no": "3",
            "co_mapped": "CO6",
            "bloom_level": "Apply",
            "category": "40% Other than Assignments & Advanced",
            "marks": 10,
        },
        {
            "id": "q5",
            "question_number": 2,
            "sub_letter": "B",
            "choice_rule": "Solve any one (10 marks each)",
            "question_text": "An e-commerce company wants to develop a personalized recommendation system from web usage logs using association rule mining. Design the workflow and evaluation criteria.",
            "module_no": "3",
            "co_mapped": "CO4",
            "bloom_level": "Analyze",
            "category": "30% GATE / Thought Provoking",
            "marks": 10,
        },
    ],
    "course_outcomes": FIXTURE_CONTEXT["course_outcomes"]
}

def main():
    print("=== TESTING ALL 5 GENERATORS ===")
    
    report = get_missing_data_report(FIXTURE_CONTEXT)
    print("Pre-flight missing data report:", report)
    
    bundle = generate_course_documents_bundle(FIXTURE_CONTEXT, FIXTURE_PAPER)
    print("\nSUCCESS! Generated documents bundle:")
    for k, v in bundle["files"].items():
        p = Path(v)
        print(f"  {k}: {p.name} (exists={p.exists()}, size={p.stat().st_size} bytes)")
    
    zip_p = Path(bundle["zip_path"])
    print(f"  Unified ZIP: {zip_p.name} (exists={zip_p.exists()}, size={zip_p.stat().st_size} bytes)")

if __name__ == "__main__":
    main()
