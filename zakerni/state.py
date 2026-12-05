"""Persistent user state, upgrade-safe schema handling, and reminder scheduling."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Callable

from zakerni.paths import state_file_path

logger = logging.getLogger("zakerni.state")

CURRENT_SCHEMA_VERSION = 3

MIN_INTERVAL_MINUTES = 5
MAX_INTERVAL_MINUTES = 720
DEFAULT_INTERVAL_MINUTES = 60

POSTPONE_OPTIONS = (5, 10, 15)
DEFAULT_POSTPONE_MINUTES = 15

MIN_FONT_SIZE = 16
MAX_FONT_SIZE = 34
DEFAULT_FONT_SIZE = 22


def parse_hhmm(value: str) -> time:
    """Parse HH:MM (24-hour) strictly; raise ValueError on invalid input."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError("تنسيق الوقت يجب أن يكون HH:MM")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("الساعة أو الدقائق خارج النطاق الصحيح")
    return time(hour=h, minute=m)


def validate_settings_values(
    interval_minutes: int,
    postpone_minutes: int,
    quiet_hours_enabled: bool,
    quiet_start: str,
    quiet_end: str,
    theme: str,
    font_size_pt: int,
) -> list[str]:
    """Return plain Arabic validation errors (empty list when valid)."""
    errors: list[str] = []
    if not (MIN_INTERVAL_MINUTES <= interval_minutes <= MAX_INTERVAL_MINUTES):
        errors.append(
            f"فترة التذكير يجب أن تكون بين {MIN_INTERVAL_MINUTES} و {MAX_INTERVAL_MINUTES} دقيقة."
        )
    if postpone_minutes not in POSTPONE_OPTIONS:
        errors.append("مدة التأجيل يجب أن تكون ٥ أو ١٠ أو ١٥ دقيقة.")
    if quiet_hours_enabled:
        try:
            t1 = parse_hhmm(quiet_start)
            t2 = parse_hhmm(quiet_end)
            if t1 == t2:
                errors.append("وقت بداية ساعات الهدوء ونهايتها لا يمكن أن يكونا متطابقين.")
        except ValueError:
            errors.append("يرجى إدخال وقت صحيح لساعات الهدوء بصيغة ساعة:دقيقة.")
    if theme not in ("light", "dark"):
        errors.append("المظهر المختار غير صالح.")
    if not (MIN_FONT_SIZE <= font_size_pt <= MAX_FONT_SIZE):
        errors.append(f"حجم النص يجب أن يكون بين {MIN_FONT_SIZE} و {MAX_FONT_SIZE}.")
    return errors


@dataclass
class Settings:
    interval_minutes: int = DEFAULT_INTERVAL_MINUTES
    postpone_minutes: int = DEFAULT_POSTPONE_MINUTES
    quiet_hours_enabled: bool = False
    quiet_start: str = "23:00"
    quiet_end: str = "06:00"
    theme: str = "light"
    font_size_pt: int = DEFAULT_FONT_SIZE
    start_with_windows: bool = False

    @classmethod
    def from_dict(cls, raw: dict | None) -> "Settings":
        if not isinstance(raw, dict):
            return cls()
        defaults = cls()

        def _int(key: str, default: int, lo: int, hi: int) -> int:
            try:
                val = int(raw.get(key, default))
                return val if lo <= val <= hi else default
            except (TypeError, ValueError):
                return default

        interval = _int("interval_minutes", defaults.interval_minutes, MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES)
        postpone = raw.get("postpone_minutes", defaults.postpone_minutes)
        try:
            postpone = int(postpone)
        except (TypeError, ValueError):
            postpone = defaults.postpone_minutes
        if postpone not in POSTPONE_OPTIONS:
            postpone = defaults.postpone_minutes

        q_enabled = bool(raw.get("quiet_hours_enabled", defaults.quiet_hours_enabled))
        q_start = str(raw.get("quiet_start", defaults.quiet_start))
        q_end = str(raw.get("quiet_end", defaults.quiet_end))
        try:
            parse_hhmm(q_start)
            parse_hhmm(q_end)
        except ValueError:
            q_start, q_end = defaults.quiet_start, defaults.quiet_end

        theme = raw.get("theme", defaults.theme)
        if theme not in ("light", "dark"):
            theme = defaults.theme

        font_size = _int("font_size_pt", defaults.font_size_pt, MIN_FONT_SIZE, MAX_FONT_SIZE)
        autostart = bool(raw.get("start_with_windows", defaults.start_with_windows))

        return cls(
            interval_minutes=interval,
            postpone_minutes=postpone,
            quiet_hours_enabled=q_enabled,
            quiet_start=q_start,
            quiet_end=q_end,
            theme=theme,
            font_size_pt=font_size,
            start_with_windows=autostart,
        )


@dataclass
class AppState:
    schema_version: int = CURRENT_SCHEMA_VERSION
    current_verse_id: int = 1
    bookmarks: list[int] = field(default_factory=list)
    paused_until_date: str | None = None
    snoozed_until_iso: str | None = None
    next_due_iso: str | None = None
    settings: Settings = field(default_factory=Settings)

    @classmethod
    def from_dict(
        cls,
        raw: dict | None,
        total_verses: int = 6236,
        legacy_passage_to_verse: dict[int, int] | None = None,
    ) -> "AppState":
        """Load current verse-based state, migrating older passage-based JSON once.

        In schema v2, ``current_passage_id`` and ``bookmarks`` were passage IDs.
        They are translated through the database's legacy map and immediately
        persisted as verse IDs by StateStore.save. Unknown old IDs safely reset
        to the first verse instead of guessing a position.
        """
        if not isinstance(raw, dict):
            return cls()

        try:
            raw_version = int(raw.get("schema_version", 0))
        except (TypeError, ValueError):
            raw_version = 0
        verse_schema = raw_version >= CURRENT_SCHEMA_VERSION or "current_verse_id" in raw
        legacy_map = legacy_passage_to_verse or {}

        if verse_schema:
            raw_id = raw.get("current_verse_id", 1)
            raw_bookmarks = raw.get("bookmarks", [])
            position_is_verse = True
        else:
            raw_id = raw.get("current_passage_id", raw.get("passage_index", 1))
            raw_bookmarks = raw.get("bookmarks", [])
            position_is_verse = False

        try:
            stored_id = int(raw_id)
        except (TypeError, ValueError):
            stored_id = 1
        if position_is_verse:
            verse_id = stored_id if 1 <= stored_id <= total_verses else 1
        else:
            verse_id = legacy_map.get(stored_id, 1)
            if not (1 <= verse_id <= total_verses):
                verse_id = 1

        bookmarks: list[int] = []
        if isinstance(raw_bookmarks, list):
            seen: set[int] = set()
            for item in raw_bookmarks:
                try:
                    item_id = int(item)
                except (TypeError, ValueError):
                    continue
                if position_is_verse:
                    verse_bookmark = item_id
                else:
                    verse_bookmark = legacy_map.get(item_id)
                if (
                    verse_bookmark is not None
                    and 1 <= verse_bookmark <= total_verses
                    and verse_bookmark not in seen
                ):
                    seen.add(verse_bookmark)
                    bookmarks.append(verse_bookmark)

        paused_date = raw.get("paused_until_date")
        if paused_date is not None:
            paused_date = str(paused_date)
            try:
                datetime.strptime(paused_date, "%Y-%m-%d")
            except ValueError:
                paused_date = None

        def _opt_iso(key: str) -> str | None:
            val = raw.get(key)
            if not val:
                return None
            try:
                datetime.fromisoformat(str(val))
                return str(val)
            except ValueError:
                return None

        settings_raw = raw.get("settings")
        # Also accept flat legacy keys if schema_version == 1.
        if settings_raw is None and any(k in raw for k in ("interval_minutes", "theme", "font_size_pt")):
            settings_raw = raw

        return cls(
            schema_version=CURRENT_SCHEMA_VERSION,
            current_verse_id=verse_id,
            bookmarks=bookmarks,
            paused_until_date=paused_date,
            snoozed_until_iso=_opt_iso("snoozed_until_iso"),
            next_due_iso=_opt_iso("next_due_iso"),
            settings=Settings.from_dict(settings_raw),
        )


class StateStore:
    """Atomic JSON persistence in %LOCALAPPDATA%\\Zakerni\\state.json."""

    def __init__(
        self,
        data_dir: Path | None = None,
        total_verses: int = 6236,
        legacy_passage_to_verse: dict[int, int] | None = None,
        legacy_passage_map_loader: Callable[[], dict[int, int]] | None = None,
    ) -> None:
        self.path = state_file_path(data_dir)
        self.total_verses = total_verses
        self.legacy_passage_to_verse = legacy_passage_to_verse or {}
        self.legacy_passage_map_loader = legacy_passage_map_loader

    def load(self) -> AppState:
        if not self.path.exists():
            return AppState()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            try:
                raw_version = int(raw.get("schema_version", 0)) if isinstance(raw, dict) else 0
            except (TypeError, ValueError):
                raw_version = 0
            is_legacy_position = (
                isinstance(raw, dict)
                and "current_verse_id" not in raw
                and raw_version < CURRENT_SCHEMA_VERSION
            )
            if (
                is_legacy_position
                and not self.legacy_passage_to_verse
                and self.legacy_passage_map_loader is not None
            ):
                self.legacy_passage_to_verse = self.legacy_passage_map_loader()
            return AppState.from_dict(
                raw,
                total_verses=self.total_verses,
                legacy_passage_to_verse=self.legacy_passage_to_verse,
            )
        except Exception as exc:
            logger.error("Corrupt state file at %s (%s); backing up and resetting safely.", self.path, exc)
            backup = self.path.with_name(f"state.corrupt.{int(datetime.now().timestamp())}.json")
            try:
                self.path.replace(backup)
            except OSError:
                pass
            return AppState()

    def save(self, state: AppState) -> None:
        state.schema_version = CURRENT_SCHEMA_VERSION
        payload = json.dumps(asdict(state), ensure_ascii=False, indent=2)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix="state_", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


class ReminderScheduler:
    """Pure scheduling and reading-position state transitions."""

    def __init__(self, state: AppState, total_verses: int = 6236) -> None:
        self.state = state
        self.total_verses = total_verses

    @staticmethod
    def is_in_quiet_hours(now: datetime, settings: Settings) -> bool:
        if not settings.quiet_hours_enabled:
            return False
        start = parse_hhmm(settings.quiet_start)
        end = parse_hhmm(settings.quiet_end)
        if start == end:
            return False
        cur = now.time().replace(second=0, microsecond=0)
        if start < end:
            return start <= cur < end
        # Crosses midnight, e.g. 23:00 -> 06:00
        return cur >= start or cur < end

    @staticmethod
    def next_quiet_end(now: datetime, settings: Settings) -> datetime:
        end = parse_hhmm(settings.quiet_end)
        candidate = now.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    @staticmethod
    def is_paused_today(now: datetime, state: AppState) -> bool:
        if not state.paused_until_date:
            return False
        return state.paused_until_date == now.strftime("%Y-%m-%d")

    @staticmethod
    def end_of_today(now: datetime) -> datetime:
        tomorrow = (now + timedelta(days=1)).date()
        return datetime.combine(tomorrow, time(0, 0))

    def ensure_initialized(self, now: datetime) -> None:
        if self.state.next_due_iso is None:
            due = now + timedelta(minutes=self.state.settings.interval_minutes)
            self.state.next_due_iso = due.isoformat(timespec="seconds")

    def compute_next_fire(self, now: datetime) -> tuple[datetime, str]:
        """Return (effective_fire_datetime, state_reason)."""
        self.ensure_initialized(now)

        # Clean up stale pause date from previous days
        if self.state.paused_until_date and not self.is_paused_today(now, self.state):
            self.state.paused_until_date = None

        if self.is_paused_today(now, self.state):
            resume_dt = self.end_of_today(now)
            if self.is_in_quiet_hours(resume_dt, self.state.settings):
                resume_dt = self.next_quiet_end(resume_dt, self.state.settings)
            return resume_dt, "paused"

        if self.state.snoozed_until_iso:
            snooze_dt = datetime.fromisoformat(self.state.snoozed_until_iso)
            if snooze_dt > now:
                if self.is_in_quiet_hours(snooze_dt, self.state.settings):
                    return self.next_quiet_end(snooze_dt, self.state.settings), "quiet_hours"
                return snooze_dt, "snoozed"
            # Snooze elapsed -> due now unless quiet hours
            if self.is_in_quiet_hours(now, self.state.settings):
                return self.next_quiet_end(now, self.state.settings), "quiet_hours"
            return now, "snoozed"

        due_dt = datetime.fromisoformat(self.state.next_due_iso)  # type: ignore[arg-type]
        if due_dt < now:
            due_dt = now
        if self.is_in_quiet_hours(due_dt, self.state.settings):
            return self.next_quiet_end(due_dt, self.state.settings), "quiet_hours"
        return due_dt, "scheduled"

    def is_due(self, now: datetime) -> bool:
        if self.is_paused_today(now, self.state):
            return False
        if self.is_in_quiet_hours(now, self.state.settings):
            return False
        fire_dt, _ = self.compute_next_fire(now)
        return fire_dt <= now

    def mark_read(self, now: datetime) -> int:
        """Advance one verse, wrapping after the final verse, and schedule next interval."""
        next_verse_id = self.state.current_verse_id + 1
        if next_verse_id > self.total_verses:
            next_verse_id = 1
        self.state.current_verse_id = next_verse_id
        self.state.snoozed_until_iso = None
        self.state.next_due_iso = (
            now + timedelta(minutes=self.state.settings.interval_minutes)
        ).isoformat(timespec="seconds")
        return next_verse_id

    def postpone(self, now: datetime, minutes: int | None = None) -> datetime:
        """Snooze without advancing the saved reading position."""
        mins = minutes if minutes is not None else self.state.settings.postpone_minutes
        snooze_dt = now + timedelta(minutes=mins)
        self.state.snoozed_until_iso = snooze_dt.isoformat(timespec="seconds")
        return snooze_dt

    def dismiss(self, now: datetime) -> datetime:
        """Dismiss without advancing position; schedule next regular interval."""
        self.state.snoozed_until_iso = None
        due_dt = now + timedelta(minutes=self.state.settings.interval_minutes)
        self.state.next_due_iso = due_dt.isoformat(timespec="seconds")
        return due_dt

    def pause_for_today(self, now: datetime) -> None:
        self.state.paused_until_date = now.strftime("%Y-%m-%d")

    def resume_today(self, now: datetime) -> None:
        self.state.paused_until_date = None
        if self.state.next_due_iso:
            due_dt = datetime.fromisoformat(self.state.next_due_iso)
            if due_dt < now:
                self.state.next_due_iso = (
                    now + timedelta(minutes=self.state.settings.interval_minutes)
                ).isoformat(timespec="seconds")

    def set_reading_position(self, verse_id: int) -> None:
        if not (1 <= verse_id <= self.total_verses):
            raise ValueError(f"Verse id out of range: {verse_id}")
        self.state.current_verse_id = verse_id

    def toggle_bookmark(self, verse_id: int) -> bool:
        if verse_id in self.state.bookmarks:
            self.state.bookmarks.remove(verse_id)
            return False
        self.state.bookmarks.append(verse_id)
        return True

    def remove_bookmark(self, verse_id: int) -> None:
        if verse_id in self.state.bookmarks:
            self.state.bookmarks.remove(verse_id)

    def apply_settings(self, new_settings: Settings, now: datetime) -> None:
        old_interval = self.state.settings.interval_minutes
        self.state.settings = new_settings
        if new_settings.interval_minutes != old_interval or self.state.next_due_iso is None:
            self.state.next_due_iso = (
                now + timedelta(minutes=new_settings.interval_minutes)
            ).isoformat(timespec="seconds")
