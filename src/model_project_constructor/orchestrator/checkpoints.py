"""Envelope-based checkpoint store (architecture-plan §6, §12).

Each inter-agent handoff is wrapped in a :class:`HandoffEnvelope` and
written to disk under ``<base_dir>/<run_id>/<payload_type>.json``. The
store is intentionally flat:

- No database, no migrations, no locking. A pipeline run is sequential
  and single-writer per §4, so the filesystem is sufficient.
- The key is ``payload_type``, not ``source_agent``. The registry already
  maps payload types to their canonical source (only the Website Agent
  produces ``RepoProjectResult``, only Intake produces ``IntakeReport``),
  so prefixing the filename with the source would be redundant.
- Re-running a pipeline with the same ``run_id`` overwrites the previous
  checkpoint. Resumption support (reading back an envelope and skipping
  an earlier stage) is deferred to Phase 6, but the on-disk format is
  ready for it.
- Beside the steps a run may keep ONE more file, ``run.choices.json``: what
  ``scripts/run_pipeline.py`` was told to do (which model service, which
  database, which host, whether it is a demonstration). It is written once,
  before the first step, so that ``--resume`` reuses those choices instead of
  rebuilding the run from whatever is typed (readiness audit of 2026-12-04,
  finding B2). The store saves and returns it; it never reads its fields.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel

from model_project_constructor.schemas.envelope import HandoffEnvelope
from model_project_constructor.schemas.registry import load_payload

#: The run-choices file's name. It ends in ``.choices.json`` so that neither listing below takes it
#: for a step (every other ``*.json``) or a terminal result (``*.result.json``).
CHOICES_FILE_NAME = "run.choices.json"
_CHOICES_SUFFIX = ".choices.json"


class CheckpointStore:
    """Persist and retrieve pipeline handoff artifacts on disk.

    Two kinds of artifacts are stored under ``<base_dir>/<run_id>/``:

    - **Envelopes**: inter-agent handoffs wrapped in a
      :class:`HandoffEnvelope` and written as ``<payload_type>.json``.
      These are what resumption replays.
    - **Terminal results**: the orchestrator's own outputs (most
      importantly the final ``RepoProjectResult``), written via
      :meth:`save_result` as ``<name>.json`` with a plain Pydantic
      model_dump. They are NOT wrapped in an envelope because the
      Phase 1 envelope invariant is that the orchestrator never
      *receives* an envelope — it only sends them between agents.
    - **Run choices**: one ``run.choices.json`` per run, written once by
      :meth:`save_choices`. Neither an envelope nor a result, and listed as
      neither.
    """

    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)

    def _run_dir(self, run_id: str) -> Path:
        return self.base_dir / run_id

    def _envelope_path(self, run_id: str, payload_type: str) -> Path:
        return self._run_dir(run_id) / f"{payload_type}.json"

    def _result_path(self, run_id: str, name: str) -> Path:
        return self._run_dir(run_id) / f"{name}.result.json"

    def save(self, envelope: HandoffEnvelope) -> Path:
        """Write ``envelope`` to ``<base_dir>/<run_id>/<payload_type>.json``.

        Creates the run directory on first write. Returns the path the
        envelope was written to so callers can log / assert on it.
        """

        run_dir = self._run_dir(envelope.run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        path = self._envelope_path(envelope.run_id, envelope.payload_type)
        # UTF-8 is named, not left to the locale: pydantic writes non-ASCII as itself. A default
        # that cannot encode it (an ASCII default refuses any non-ASCII; cp1252 refuses an arrow
        # or U+2208) raised after the stage that produced the text and left a 0-byte file that
        # made --resume fail; one that can (cp1252 and U+00E9) wrote bytes a UTF-8 reader rejects.
        path.write_text(envelope.model_dump_json(indent=2), encoding="utf-8")
        return path

    def save_result(self, run_id: str, name: str, model: BaseModel) -> Path:
        """Persist the orchestrator's terminal artifact (non-envelope).

        Written alongside the envelopes in the same run directory, with
        a ``.result.json`` suffix so it does not collide with the
        envelope filename namespace even if ``name`` happens to match a
        registered payload type.
        """

        run_dir = self._run_dir(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        path = self._result_path(run_id, name)
        path.write_text(model.model_dump_json(indent=2), encoding="utf-8")
        return path

    def load(self, run_id: str, payload_type: str) -> HandoffEnvelope:
        """Read a previously-saved envelope. Raises ``FileNotFoundError``."""

        path = self._envelope_path(run_id, payload_type)
        return HandoffEnvelope.model_validate_json(path.read_text(encoding="utf-8"))

    def load_payload(self, run_id: str, payload_type: str) -> BaseModel:
        """Load an envelope and resolve its payload via the schema registry."""

        envelope = self.load(run_id, payload_type)
        return load_payload(envelope)

    def has(self, run_id: str, payload_type: str) -> bool:
        """Return True iff an envelope for ``(run_id, payload_type)`` exists."""

        return self._envelope_path(run_id, payload_type).exists()

    def has_result(self, run_id: str, name: str) -> bool:
        """Return True iff a terminal result artifact exists."""

        return self._result_path(run_id, name).exists()

    def list_payload_types(self, run_id: str) -> list[str]:
        """Return the sorted list of payload types checkpointed for ``run_id``.

        Excludes terminal ``.result.json`` artifacts — those are not
        envelopes and are listed separately via
        :meth:`list_result_names`.
        """

        run_dir = self._run_dir(run_id)
        if not run_dir.exists():
            return []
        return sorted(
            p.stem
            for p in run_dir.glob("*.json")
            if not p.name.endswith((".result.json", _CHOICES_SUFFIX))
        )

    def list_result_names(self, run_id: str) -> list[str]:
        """Return the sorted list of terminal result artifacts for ``run_id``."""

        run_dir = self._run_dir(run_id)
        if not run_dir.exists():
            return []
        return sorted(p.name[: -len(".result.json")] for p in run_dir.glob("*.result.json"))

    def _choices_path(self, run_id: str) -> Path:
        return self._run_dir(run_id) / CHOICES_FILE_NAME

    def has_choices(self, run_id: str) -> bool:
        """Return True iff ``run_id`` has saved choices (runs made before them have none)."""

        return self._choices_path(run_id).exists()

    def save_choices(self, run_id: str, choices: BaseModel, *, new_run: bool) -> Path:
        """Write the run's choices to ``<base_dir>/<run_id>/run.choices.json``, once.

        ``new_run=True`` creates the run directory and refuses one that already exists
        (:class:`FileExistsError`), so a new run can never write over another run's steps or
        choices. ``new_run=False`` is a resumed run that had none: the directory must exist
        (:class:`FileNotFoundError`). Either way a choices file already there is refused
        (:class:`FileExistsError`): a run's choices do not change once it has started.

        The text goes to a temporary name first and is then renamed into place, so a run killed
        mid-write leaves either the whole file or none, never one cut short. The temporary name
        does not end in ``.json``, so no listing ever shows it.
        """

        run_dir = self._run_dir(run_id)
        if new_run:
            # A run id with a ``/`` names a folder inside another, as :meth:`save` has always made.
            run_dir.parent.mkdir(parents=True, exist_ok=True)
            run_dir.mkdir()
        elif not run_dir.is_dir():
            raise FileNotFoundError(f"no run directory at {run_dir}")
        final = self._choices_path(run_id)
        if final.exists():
            raise FileExistsError(f"choices already saved at {final}")
        staged = final.with_name(CHOICES_FILE_NAME + ".partial")
        try:
            staged.write_text(choices.model_dump_json(indent=2), encoding="utf-8")
            os.replace(staged, final)
        except BaseException:
            staged.unlink(missing_ok=True)
            if new_run:
                run_dir.rmdir()  # empty: this call made it, and nothing was saved in it
            raise
        return final

    def load_choices_text(self, run_id: str) -> str | None:
        """Return the saved choices as text, or ``None`` when the run has none.

        The caller validates the text: a file cut short, of another format or with fields it does
        not know is the caller's to refuse, never to treat as absent.
        """

        stored = self._choices_path(run_id)
        if not stored.exists():
            return None
        return stored.read_text(encoding="utf-8")


__all__ = ["CHOICES_FILE_NAME", "CheckpointStore"]
