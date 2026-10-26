import re
from typing import Optional


def clean_course_code(course_code: Optional[str]) -> str:
    """Sanitizes course code by removing spaces and illegal Windows filename characters, and uppercasing."""
    if not course_code:
        return ""
    # Remove whitespace and Windows illegal characters: < > : " / \ | ? * and ASCII 0-31
    return re.sub(r'[\s<>:"/\\|?*\x00-\x1f]', "", str(course_code)).upper()


def map_exam_type_to_short_tag(exam_type: Optional[str]) -> str:
    """Maps exam type descriptions to short, clean tags suitable for file names.

    Examples:
        Mid Semester Assessment 1 -> MSE1
        Mid Semester Assessment 2 -> MSE2
        End Semester Examination -> ESE
        In Semester Examination -> ISE
        Re-exam -> ReExam
    """
    if not exam_type:
        return ""
    raw = str(exam_type).strip()
    norm = re.sub(r"[\s_-]+", "", raw).lower()

    if norm in (
        "midsemesterassessment1",
        "midsemassessment1",
        "midsem1",
        "midsemester1",
        "midsemexam1",
        "midsemexamination1",
        "mse1",
    ):
        return "MSE1"
    if norm in (
        "midsemesterassessment2",
        "midsemassessment2",
        "midsem2",
        "midsemester2",
        "midsemexam2",
        "midsemexamination2",
        "mse2",
    ):
        return "MSE2"
    if norm in (
        "endsemesterexamination",
        "endsemexamination",
        "endsemesterassessment",
        "endsemassessment",
        "endsem",
        "endsemester",
        "ese",
    ):
        return "ESE"
    if norm in (
        "insemesterexamination1",
        "insemexamination1",
        "insemesterassessment1",
        "insemassessment1",
        "ise1",
    ):
        return "ISE1"
    if norm in (
        "insemesterexamination2",
        "insemexamination2",
        "insemesterassessment2",
        "insemassessment2",
        "ise2",
    ):
        return "ISE2"
    if norm in (
        "insemesterexamination",
        "insemexamination",
        "insemesterassessment",
        "insemassessment",
        "ise",
    ):
        return "ISE"
    if norm in ("reexam", "reexamination"):
        return "ReExam"

    # For any custom exam types entered by faculty, strip spaces and illegal Windows characters
    return re.sub(r'[\s<>:"/\\|?*\x00-\x1f]', "", raw)


def get_question_paper_file_stem(course_code: Optional[str], exam_type: Optional[str]) -> str:
    """Builds the single canonical file stem: <CourseCode>_<ExamType>.

    Never falls back to an ID or generic fallback; raises ValueError if either field is missing.
    """
    clean_code = clean_course_code(course_code)
    clean_exam = map_exam_type_to_short_tag(exam_type)

    if not clean_code or not clean_exam:
        missing = []
        if not clean_code:
            missing.append("Course code")
        if not clean_exam:
            missing.append("Exam type")
        raise ValueError(f"{' and '.join(missing)} required for Question Paper filename; cannot fall back to id.")

    return f"{clean_code}_{clean_exam}"


def get_question_paper_filename(
    course_code: Optional[str],
    exam_type: Optional[str],
    version: Optional[int] = None,
) -> str:
    """Builds the question paper filename with versioning for later versions (v2, v3, etc.).

    Examples:
        (OS003, MSE2, 1) -> OS003_MSE2.docx
        (OS003, MSE2, 2) -> OS003_MSE2_v2.docx
        (CN0045, MSE1, None) -> CN0045_MSE1.docx
        (ML0045, ESE, None) -> ML0045_ESE.docx
    """
    stem = get_question_paper_file_stem(course_code, exam_type)
    v_suffix = f"_v{version}" if (version is not None and version > 1) else ""
    return f"{stem}{v_suffix}.docx"


def get_model_answers_filename(
    course_code: Optional[str],
    exam_type: Optional[str],
    version: Optional[int] = None,
) -> str:
    """Builds the faculty model answers filename with versioning for later versions.

    Examples:
        (OS003, MSE2, 1) -> OS003_MSE2_ModelAnswers.docx
        (OS003, MSE2, 2) -> OS003_MSE2_v2_ModelAnswers.docx
    """
    stem = get_question_paper_file_stem(course_code, exam_type)
    v_suffix = f"_v{version}" if (version is not None and version > 1) else ""
    return f"{stem}{v_suffix}_ModelAnswers.docx"
