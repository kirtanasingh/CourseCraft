import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import docx

# Ensure backend is on sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.generators.handbook_generator import fill_handbook_template

KNOWN_TEMPLATE_LEAK_MARKERS = [
    "probabilistic graphical models",
    "engineering chemistry laboratory",
    "social media mining",
    "web-minning",
    "markov random fields",
    "factor graphs",
    "named entity recognition",
    "latent semantic indexing",
    "web spamming",
    "opinion spam",
    "opinion lexicon expansion",
    "text clustering",
    "text modelling",
]


def _extract_full_text(doc_path: Path) -> str:
    doc = docx.Document(str(doc_path))
    parts = []
    for p in doc.paragraphs:
        parts.append(p.text)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                parts.append(cell.text)
    for s in doc.sections:
        for f in [s.header, s.footer, getattr(s, "first_page_header", None), getattr(s, "first_page_footer", None)]:
            if f:
                for p in f.paragraphs:
                    parts.append(p.text)
    return " ".join(parts).lower()


class TestHandbookNoTemplateLeak(unittest.TestCase):
    def test_handbook_no_template_leak_dwm301(self):
        context_dwm = {
            "course": {
                "course_name": "Data Warehousing and Mining",
                "course_code": "DWM301",
                "semester": "V",
                "faculty_name": "Prof. Data Expert",
                "faculty_list": "Prof. Data Expert, Dr. Machine Learning",
                "department": "Information Technology",
                "program": "B.Tech in Information Technology",
            },
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Explain the architectural components and multidimensional models of a data warehouse."},
                {"co_id": "CO2", "statement": "Apply data cleaning, integration, transformation, and reduction techniques on noisy data."},
                {"co_id": "CO3", "statement": "Extract frequent itemsets and generate strong association rules using Apriori and FP-Growth."},
                {"co_id": "CO4", "statement": "Construct classification models using decision trees, Bayesian classifiers, and support vector machines."},
                {"co_id": "CO5", "statement": "Evaluate clustering partitions using k-means, hierarchical clustering, and DBSCAN algorithms."},
                {"co_id": "CO6", "statement": "Formulate advanced mining workflows for text, graph, and web data streams."},
            ],
            "modules": [
                {"title": "Introduction to Data Warehousing & Architecture", "hours": 6, "content": "Data warehouse definition, operational database systems vs data warehouses, multi-tier architecture, ETL process, enterprise warehouse, data mart, metadata repository."},
                {"title": "Multidimensional Data Models and OLAP", "hours": 6, "content": "Multidimensional data model, star schema, snowflake schema, fact constellation, measures, OLAP operations (roll-up, drill-down, slice, dice, pivot), ROLAP, MOLAP, HOLAP."},
                {"title": "Data Preprocessing and Reduction", "hours": 6, "content": "Data quality, data cleaning, data integration, data reduction (PCA, attribute subset selection), data transformation and discretization."},
                {"title": "Mining Frequent Patterns and Associations", "hours": 6, "content": "Market basket analysis, support and confidence metrics, Apriori algorithm, FP-Growth algorithm, rule generation, correlation analysis."},
                {"title": "Classification and Prediction", "hours": 6, "content": "Classification process, decision tree induction, Bayesian classification, Naive Bayes, rule-based classification, model evaluation metrics."},
                {"title": "Cluster Analysis and Advanced Mining", "hours": 6, "content": "Clustering requirements, distance measures, partitioning methods (k-means, k-medoids), hierarchical methods, density-based methods (DBSCAN), outlier detection."},
            ],
            "lab_practicals": [
                {"title": "Design a Star and Snowflake Schema for a Retail Sales Data Warehouse"},
                {"title": "Implement OLAP Operations (Roll-up, Drill-down, Slice, Dice) using SQL/Python"},
                {"title": "Data Preprocessing: Handling Missing Values, Outliers, and Scaling with Pandas/Scikit-learn"},
                {"title": "Implement the Apriori Algorithm for Market Basket Association Rule Mining"},
                {"title": "Build a Decision Tree Classifier with Hyperparameter Tuning on UCI Datasets"},
                {"title": "Implement K-Means Clustering and Evaluate Cluster Quality using Silhouette Score"},
            ],
            "textbooks": [
                {"title": "Data Mining: Concepts and Techniques", "author": "Jiawei Han, Micheline Kamber", "edition": "4th Edition, 2022"},
                {"title": "Data Mining: The Textbook", "author": "Charu C. Aggarwal", "edition": "2nd Edition, 2020"},
            ],
            "references": [
                {"title": "The Data Warehouse Toolkit", "author": "Ralph Kimball", "edition": "3rd Edition, 2013"},
                {"title": "Mining of Massive Datasets", "author": "Jure Leskovec", "edition": "3rd Edition, 2020"},
            ],
        }

        with TemporaryDirectory() as tmp_dir:
            out_path = Path(tmp_dir) / "DWM301_Handbook.docx"
            fill_handbook_template(context_dwm, out_path)
            self.assertTrue(out_path.exists())

            full_text = _extract_full_text(out_path)
            leaks = [marker for marker in KNOWN_TEMPLATE_LEAK_MARKERS if marker in full_text]
            self.assertEqual(leaks, [], f"Found residual template markers in DWM301 handbook: {leaks}")

    def test_handbook_no_template_leak_cs302(self):
        context_cs = {
            "course": {
                "course_name": "Compiler Design",
                "course_code": "CS302",
                "semester": "VI",
                "faculty_name": "Dr. Systems Architecture",
                "faculty_list": "Dr. Systems Architecture, Prof. Code Gen",
                "department": "Computer Science and Engineering",
                "program": "B.Tech in Computer Science and Engineering",
            },
            "course_outcomes": [
                {"co_id": "CO1", "statement": "Formulate regular expressions and finite automata for lexical analysis and scanner generation."},
                {"co_id": "CO2", "statement": "Construct LL(1), LR(0), SLR(1), and LALR(1) parsing tables for context-free grammars."},
                {"co_id": "CO3", "statement": "Implement syntax-directed translation schemes and intermediate code generation algorithms."},
                {"co_id": "CO4", "statement": "Design run-time memory storage allocation systems, symbol tables, and activation records."},
                {"co_id": "CO5", "statement": "Apply basic block transformations, dataflow analysis, and loop optimization techniques."},
                {"co_id": "CO6", "statement": "Generate target machine code with optimal register allocation and instruction selection."},
            ],
            "modules": [
                {"title": "Introduction to Compilers & Lexical Analysis", "hours": 6, "content": "Structure of a compiler, lexical analyzer generator, regular expressions, finite automata (NFA to DFA conversion), lexical errors."},
                {"title": "Syntax Analysis and Parsing", "hours": 7, "content": "Role of parser, context-free grammars, top-down parsing (recursive descent, LL(1)), bottom-up parsing (shift-reduce, LR(0), SLR(1), CLR(1), LALR(1))."},
                {"title": "Syntax-Directed Translation & Intermediate Code", "hours": 6, "content": "Syntax-directed definitions, synthesized and inherited attributes, dependency graphs, three-address code representation (quadruples, triples, indirect triples)."},
                {"title": "Run-Time Storage Organization & Symbol Tables", "hours": 5, "content": "Storage organization, activation records, stack allocation of space, heap management, parameter passing mechanisms, symbol table data structures."},
                {"title": "Code Optimization and Dataflow Analysis", "hours": 6, "content": "Principal sources of optimization, basic blocks and flow graphs, loop optimization, peephole optimization, global dataflow analysis."},
                {"title": "Code Generation & Register Allocation", "hours": 6, "content": "Issues in code generator design, target language architecture, simple code generator, register allocation via graph coloring, instruction scheduling."},
            ],
            "lab_practicals": [
                {"title": "Implement a Lexical Analyzer (Scanner) for a C-like Language using Flex"},
                {"title": "Construct an LL(1) Parsing Table and Predictive Parser in C++"},
                {"title": "Implement an LALR(1) Parser using Bison/Yacc for an Arithmetic Grammar"},
                {"title": "Generate Three-Address Code (Quadruples) for Intermediate Representation"},
                {"title": "Implement Local Basic Block Optimization: Common Subexpression Elimination"},
                {"title": "Implement Register Allocation using Chaitin's Graph Coloring Algorithm"},
            ],
            "textbooks": [
                {"title": "Compilers: Principles, Techniques, and Tools", "author": "Alfred V. Aho, Monica S. Lam, Ravi Sethi, Jeffrey D. Ullman", "edition": "2nd Edition, 2006"},
                {"title": "Engineering a Compiler", "author": "Keith D. Cooper, Linda Torczon", "edition": "3rd Edition, 2022"},
            ],
            "references": [
                {"title": "Modern Compiler Implementation in C", "author": "Andrew W. Appel", "edition": "2004"},
                {"title": "Crafting a Compiler", "author": "Charles N. Fischer, Ron K. Cytron, Richard J. LeBlanc", "edition": "2009"},
            ],
        }

        with TemporaryDirectory() as tmp_dir:
            out_path = Path(tmp_dir) / "CS302_Handbook.docx"
            fill_handbook_template(context_cs, out_path)
            self.assertTrue(out_path.exists())

            full_text = _extract_full_text(out_path)
            leaks = [marker for marker in KNOWN_TEMPLATE_LEAK_MARKERS if marker in full_text]
            self.assertEqual(leaks, [], f"Found residual template markers in CS302 handbook: {leaks}")


if __name__ == "__main__":
    unittest.main()
