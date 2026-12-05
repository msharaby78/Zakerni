"""Persistent user state, upgrade-safe schema handling, and reminder scheduling."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
import json
import logging
import os
from pathlib import Path
import tempfile

from zakerni.paths import state_file_path

logger = logging.getLogger("zakerni.state")

CURRENT_SCHEMA_VERSION = 2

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
    current_passage_id: int = 1
    bookmarks: list[int] = field(default_factory=list)
    paused_until_date: str | None = None
    snoozed_until_iso: str | None = None
    next_due_iso: str | None = None
    settings: Settings = field(default_factory=Settings)

    @classmethod
    def from_dict(cls, raw: dict | None, total_passages: int = 599) -> "AppState":
        if not isinstance(raw, dict):
            return cls()

        # Support migrating from hypothetical v1 field names if encountered
        raw_pid = raw.get("current_passage_id", raw.get("passage_index", 1))
        try:
            pid = int(raw_pid)
        except (TypeError, ValueError):
            pid = 1
        if not (1 <= pid <= total_passages):
            pid = 1

        raw_bm = raw.get("bookmarks", [])
        bookmarks: list[int] = []
        if isinstance(raw_bm, list):
            seen: set[int] = set()
            for item in raw_bm:
                try:
                    b_id = int(item)
                    if 1 <= b_id <= total_passages and b_id not in seen:
                        seen.add(b_id)
                        bookmarks.append(b_id)
                except (TypeError, ValueError):
                    continue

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
        # Also accept flat legacy keys if schema_version == 1
        if settings_raw is None and any(k in raw for k in ("interval_minutes", "theme", "font_size_pt")):
            settings_raw = raw

        return cls(
            schema_version=CURRENT_SCHEMA_VERSION,
            current_passage_id=pid,
            bookmarks=bookmarks,
            paused_until_date=paused_date,
            snoozed_until_iso=_opt_iso("snoozed_until_iso"),
            next_due_iso=_opt_iso("next_due_iso"),
            settings=Settings.from_dict(settings_raw),
        )


class StateStore:
    """Atomic JSON persistence in %LOCALAPPDATA%\\Zakerni\\state.json."""

    def __init__(self, data_dir: Path | None = None, total_passages: int = 599) -> None:
        self.path = state_file_path(data_dir)
        self.total_passages = total_passages

    def load(self) -> AppState:
        if not self.path.exists():
            return AppState()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return AppState.from_dict(raw, total_passages=self.total_passages)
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

    def __init__(self, state: AppState, total_passages: int = 599) -> None:
        self.state = state
        self.total_passages = total_passages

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
        """Advance reading position to the next passage and schedule next interval."""
        next_pid = self.state.current_passage_id + 1
        if next_pid > self.total_passages:
            next_pid = 1
        self.state.current_passage_id = next_pid
        self.state.snoozed_until_iso = None
        self.state.next_due_iso = (
            now + timedelta(minutes=self.state.settings.interval_minutes)
        ).isoformat(timespec="seconds")
        return next_pid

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

    def set_reading_position(self, passage_id: int) -> None:
        if not (1 <= passage_id <= self.total_passages):
            raise ValueError(f"Passage id out of range: {passage_id}")
        self.state.current_passage_id = passage_id

    def toggle_bookmark(self, passage_id: int) -> bool:
        if passage_id in self.state.bookmarks:
            self.state.bookmarks.remove(passage_id)
            return False
        self.state.bookmarks.append(passage_id)
        return True

    def remove_bookmark(self, passage_id: int) -> None:
        if passage_id in self.state.bookmarks:
            self.state.bookmarks.remove(passage_id)

    def apply_settings(self, new_settings: Settings, now: datetime) -> None:
        old_interval = self.state.settings.interval_minutes
        self.state.settings = new_settings
        if new_settings.interval_minutes != old_interval or self.state.next_due_iso is None:
            self.state.next_due_iso = (
                now + timedelta(minutes=new_settings.interval_minutes)
            ).isoformat(timespec="seconds")
