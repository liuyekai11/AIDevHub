"""Local code analysis (Task F3-A / F3-B): structure, references, locate, impact.

The layer is read-only and offline. It reads project files exclusively
through :class:`~app.projects.file_access.ProjectFileAccess` (F2), never
imports an AI provider, never touches the database and never writes.
"""
from .budgets import (
    DEFAULT_MAX_ANALYSIS_FILES, DEFAULT_MAX_ANALYSIS_SECONDS,
    DEFAULT_MAX_STRUCTURE_CHARS, DEFAULT_MAX_SUMMARY_CHARS, BudgetMeter,
    MAX_STRUCTURE_READ_CHARS, StructureBudget,
)
from .models import (
    ANALYSIS_VERSION, CODE_CLASS, CODE_FUNCTION, CODE_METHOD,
    CODE_VARIABLE, IMPACT_RISKS, PARSE_AST, PARSE_REGEX, REFERENCE_KINDS,
    RISK_HIGH, RISK_LOW, RISK_MEDIUM, RISK_UNKNOWN, SYMBOL_KINDS, ImportEdge,
    ImportGraph, ModuleEdge, Skipped, StructureIndex, Symbol, SymbolRef,
)
from .structure import (
    PYTHON_SUFFIXES, STRUCTURE_SUFFIXES, FileStructure, extract_python,
    extract_regex, is_python, python_tokens, suffix_of, supports,
)
from .service import AnalysisService

__all__ = [
    "ANALYSIS_VERSION", "CODE_CLASS", "CODE_FUNCTION", "CODE_METHOD",
    "CODE_VARIABLE", "IMPACT_RISKS", "PARSE_AST", "PARSE_REGEX",
    "REFERENCE_KINDS", "RISK_HIGH", "RISK_LOW", "RISK_MEDIUM", "RISK_UNKNOWN",
    "SYMBOL_KINDS", "DEFAULT_MAX_ANALYSIS_FILES", "DEFAULT_MAX_ANALYSIS_SECONDS",
    "DEFAULT_MAX_STRUCTURE_CHARS", "DEFAULT_MAX_SUMMARY_CHARS",
    "MAX_STRUCTURE_READ_CHARS", "BudgetMeter", "StructureBudget",
    "AnalysisService", "FileStructure", "ImportEdge", "ImportGraph",
    "ModuleEdge",
    "PYTHON_SUFFIXES", "STRUCTURE_SUFFIXES", "Skipped", "StructureIndex",
    "Symbol", "SymbolRef", "extract_python", "extract_regex", "is_python",
    "python_tokens", "suffix_of", "supports",
]
