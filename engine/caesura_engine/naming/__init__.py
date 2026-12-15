"""Naming: Section + conventions (shared/data/conventions) -> title, file name, library path and suggested tags."""

from caesura_engine.naming.conventions import Conventions, load
from caesura_engine.naming.files import safe_name, section_path
from caesura_engine.naming.people import proposal, scan_library, to_authority
from caesura_engine.naming.project import name_sections
from caesura_engine.naming.tags import album, tracks, work_tags
from caesura_engine.naming.titles import Character, NamingOptions, SectionInfo, roman, title

__all__ = [
    "Character", "Conventions", "NamingOptions", "SectionInfo", "album", "load", "name_sections", "proposal",
    "roman", "safe_name", "scan_library", "section_path", "title", "to_authority", "tracks", "work_tags",
]
