"""Backward-compatible patient-domain imports for shared calendar conversion."""

from dr_saadat.apps.core.domain.jalali import jalali_to_gregorian

__all__ = ["jalali_to_gregorian"]
