"""
Single source of truth for department codes and program names — imported by
both the auth schemas (registration) and course schemas (course creation /
upload), so the two lists can never drift out of sync with each other.
"""

from enum import Enum


class DepartmentCode(str, Enum):
    INFT = "INFT"
    CMPN = "CMPN"
    EXCS = "EXCS"
    EXTC = "EXTC"
    BIOM = "BIOM"


class ProgramName(str, Enum):
    INFT = "B.Tech in Information Technology"
    CMPN = "B.Tech in Computer Engineering"
    EXCS = "B.Tech in Electronics and Computer Science"
    EXTC = "B.Tech in Electronics and Telecommunication"
    BIOM = "B.Tech in Biomedical Engineering"


# Lets the frontend (or a course-creation default) derive the full program
# name straight from the department code a faculty member already picked at
# registration, instead of asking them to pick it twice.
DEPARTMENT_TO_PROGRAM: dict[DepartmentCode, ProgramName] = {
    DepartmentCode.INFT: ProgramName.INFT,
    DepartmentCode.CMPN: ProgramName.CMPN,
    DepartmentCode.EXCS: ProgramName.EXCS,
    DepartmentCode.EXTC: ProgramName.EXTC,
    DepartmentCode.BIOM: ProgramName.BIOM,
}
