from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


MIN_DURATION = 0.001


@dataclass(frozen=True)
class Segment:
    start: float
    end: float

    def __post_init__(self) -> None:
        if self.start < 0:
            raise ValueError("segment start must be non-negative")
        if self.end <= self.start:
            raise ValueError("segment end must be greater than start")

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class EditState:
    source_path: Path
    source_duration: float
    segment: Segment
    history: list[Segment] = field(default_factory=list)

    @classmethod
    def from_source(cls, source_path: str | Path, source_duration: float) -> "EditState":
        if source_duration <= 0:
            raise ValueError("source duration must be positive")
        return cls(Path(source_path), source_duration, Segment(0.0, float(source_duration)))

    @property
    def current_duration(self) -> float:
        return self.segment.duration

    def absolute_range_for_selection(self, selection_start: float, selection_end: float) -> Segment:
        selection_start = max(0.0, min(float(selection_start), self.current_duration))
        selection_end = max(0.0, min(float(selection_end), self.current_duration))
        if selection_end - selection_start < MIN_DURATION:
            raise ValueError("trim selection is too short")
        return Segment(self.segment.start + selection_start, self.segment.start + selection_end)

    def apply_trim(self, selection_start: float, selection_end: float) -> Segment:
        next_segment = self.absolute_range_for_selection(selection_start, selection_end)
        self.history.append(self.segment)
        self.segment = next_segment
        return self.segment

    def can_undo(self) -> bool:
        return bool(self.history)

    def undo(self) -> Segment:
        if not self.history:
            raise IndexError("nothing to undo")
        self.segment = self.history.pop()
        return self.segment
