"""Local, user-bound product records. Never a public authentication boundary."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from uuid import uuid4

from .adaptive_policy import SupportActorCritic, context_key, plan_action
from .episodic_memory import score_episode_relevance
from .schemas import UserStateReport
from .sqlite_memory import SqlitePsychologicalMemoryService


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class CompanionStore:
    def __init__(self, memory: SqlitePsychologicalMemoryService):
        self.memory = memory
        self.user_id = memory.user_id
        with memory._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS companion_items (
                    user_id TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL,
                    payload TEXT NOT NULL, PRIMARY KEY(user_id, kind, id)
                );
                CREATE INDEX IF NOT EXISTS companion_policy_feedback ON companion_items(user_id)
                    WHERE kind='turn' AND json_extract(payload,'$.feedback') IN ('helpful','unhelpful');
                CREATE INDEX IF NOT EXISTS companion_policy_predecessor ON companion_items(
                    user_id, json_extract(payload,'$.previous_turn_id')
                ) WHERE kind='turn';
            """)

    def get(self, kind, item_id):
        with self.memory._connect() as db:
            row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind=? AND id=?",
                (self.user_id, kind, item_id),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, kind, item_id, payload):
        with self.memory._connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO companion_items VALUES (?,?,?,?)",
                (self.user_id, kind, item_id, json.dumps(payload, ensure_ascii=False)),
            )
        return payload

    def list(self, kind, limit=100):
        with self.memory._connect() as db:
            rows = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind=? ORDER BY rowid DESC LIMIT ?",
                (self.user_id, kind, limit),
            ).fetchall()
        return [json.loads(r[0]) for r in rows]

    def effective_consent(self) -> dict[str, bool]:
        raw = self.get("consent", "current")
        if not isinstance(raw, dict):
            return {
                "accepted": False,
                "adult_confirmed": False,
                "retain_conversation": False,
                "allow_cloud_processing": False,
                "can_participate": False,
            }
        accepted = bool(raw.get("accepted"))
        adult_confirmed = bool(raw.get("adult_confirmed"))
        can_participate = accepted and adult_confirmed
        return {
            "accepted": accepted,
            "adult_confirmed": adult_confirmed,
            "retain_conversation": can_participate and bool(raw.get("retain_conversation")),
            "allow_cloud_processing": can_participate
            and bool(raw.get("allow_cloud_processing")),
            "can_participate": can_participate,
        }

    def update_turn(self, turn_id, **changes):
        # Transactions prevent playback/feedback from overwriting each other.
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='turn' AND id=?",
                (self.user_id, turn_id),
            ).fetchone()
            if not row:
                return None
            payload = {**json.loads(row[0]), **changes}
            if (
                payload.get("record_id")
                and payload.get("feedback_updated_at")
                and ("feedback" in changes or "record_id" in changes)
            ):
                self.memory.correct(
                    payload["record_id"],
                    {"interaction_feedback": payload["feedback"]},
                    connection=db,
                )
            db.execute(
                "UPDATE companion_items SET payload=? WHERE user_id=? AND kind='turn' AND id=?",
                (json.dumps(payload, ensure_ascii=False), self.user_id, turn_id),
            )
        return payload

    def support_policy(self, synthetic=False):
        """Rebuild bounded weights from one snapshot, including changed or withdrawn votes."""
        with self.memory._connect() as db:
            rows = db.execute(
                """
                SELECT t.payload, (
                    SELECT json_extract(n.payload,'$.trace.support_policy.context')
                    FROM companion_items n WHERE n.user_id=t.user_id AND n.kind='turn'
                    AND json_extract(n.payload,'$.previous_turn_id')=t.id
                    AND json_extract(n.payload,'$.scope')=json_extract(t.payload,'$.scope')
                    AND coalesce(json_extract(n.payload,'$.synthetic'),0)=?
                    ORDER BY n.rowid LIMIT 1
                ) AS next_state
                FROM companion_items t WHERE t.user_id=? AND t.kind='turn'
                AND json_extract(t.payload,'$.feedback') IN ('helpful','unhelpful')
                AND coalesce(json_extract(t.payload,'$.synthetic'),0)=?
                AND json_extract(t.payload,'$.generation')='completed'
                AND coalesce(json_extract(t.payload,'$.playback'),'')!='interrupted'
                AND json_extract(t.payload,'$.state_estimate.risk_level')='low'
                AND json_extract(t.payload,'$.trace.source') IN ('model','rules','fallback')
                AND NOT coalesce(json_extract(t.payload,'$.trace.output_safety_override'),0)
                AND NOT coalesce(json_extract(t.payload,'$.trace.output_policy_override'),0)
                AND NOT coalesce(json_extract(t.payload,'$.trace.late_output_flag'),0)
                AND (json_extract(t.payload,'$.trace.support_policy') IS NOT NULL
                     OR json_extract(t.payload,'$.policy_version') IS NULL)
                ORDER BY t.rowid DESC LIMIT 128
            """,
                (synthetic, self.user_id, synthetic),
            ).fetchall()
        policy = SupportActorCritic()
        for row in reversed(rows):
            turn = json.loads(row["payload"])
            trace = turn["trace"]
            plan = trace.get("support_policy")
            if plan:
                state, action = plan["context"], plan["action"]
            else:
                # Older turns only stored the primary strategy. Recover an action
                # when the secondary is known or the primary is unambiguous.
                coord = trace.get("coordination") or {}
                if coord.get("winner_role") == "safety":
                    continue
                intent = turn.get("intent") or {}
                primary = turn.get("final_strategy")
                if primary == "validate_and_ground":
                    continue  # Historical data did not distinguish a safety check.
                preference = intent.get("advice_preference", "unspecified")
                if primary == "supportive_listening" and preference != "declined":
                    continue
                action = plan_action(primary, "reflect_feelings")
                if action is None:
                    continue
                emotion = turn["state_estimate"].get("emotion", {})
                strained = any(v is not None and v >= 0.7 for v in emotion.values())
                state = context_key(
                    intent.get("primary", "unknown"), strained, preference
                )
            reward = 1 if turn["feedback"] == "helpful" else -1
            policy.observe(state, action, reward, row["next_state"])
        return policy

    def invalidate_snapshots(self, deleted_record_id=None):
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id,payload FROM companion_items WHERE user_id=? AND kind='turn'",
                (self.user_id,),
            ).fetchall()
            for row in rows:
                payload = json.loads(row[1])
                if deleted_record_id and payload.get("record_id") == deleted_record_id:
                    for segment in payload.get("sent_segments", []):
                        db.execute(
                            "DELETE FROM companion_items WHERE user_id=? AND kind='playback' AND id=?",
                            (self.user_id, f"{row[0]}:{segment['id']}"),
                        )
                    db.execute(
                        "DELETE FROM companion_items WHERE user_id=? AND kind='turn' AND id=?",
                        (self.user_id, row[0]),
                    )
                else:
                    payload["history_context"] = None
                    payload["history_invalidated"] = True
                    db.execute(
                        "UPDATE companion_items SET payload=? WHERE user_id=? AND kind='turn' AND id=?",
                        (json.dumps(payload, ensure_ascii=False), self.user_id, row[0]),
                    )

    def event(self, name, *, duration_ms=None, outcome=None):
        # No arbitrary text or caller-supplied attributes accepted.
        event_id = uuid4().hex
        return self.put(
            "event",
            event_id,
            {
                "id": event_id,
                "timestamp": utc_now(),
                "name": name,
                "duration_ms": duration_ms,
                "outcome": outcome,
            },
        )

    def action_history(self):
        # Scores live in states. Resolve both links in one snapshot so edits and
        # deletions also take effect in the chart and recommendation evidence.
        with self.memory._connect() as db:
            rows = db.execute(
                """
                SELECT a.payload, b.payload AS before_state, f.payload AS after_state
                FROM companion_items a
                LEFT JOIN states b ON b.user_id=a.user_id
                    AND b.id=json_extract(a.payload,'$.tracking.before_id')
                LEFT JOIN states f ON f.user_id=a.user_id
                    AND f.id=json_extract(a.payload,'$.tracking.after_id')
                WHERE a.user_id=? AND a.kind='action'
                ORDER BY json_extract(a.payload,'$.created_at') DESC, a.rowid DESC
            """,
                (self.user_id,),
            ).fetchall()
        actions = []
        for row in rows:
            action = json.loads(row["payload"])
            if tracking := action.get("tracking"):
                dim = tracking["dimension"]
                for phase in ("before", "after"):
                    payload = row[f"{phase}_state"]
                    value = json.loads(payload)["emotion"].get(dim) if payload else None
                    tracking[phase] = (
                        round(value * 10, 2) if value is not None else None
                    )
            actions.append(action)
        return actions

    @contextmanager
    def _edit_action(self, action_id):
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='action' AND id=?",
                (self.user_id, action_id),
            ).fetchone()
            if row is None:
                raise KeyError(action_id)
            action = json.loads(row[0])
            action["updated_at"] = utc_now()
            yield db, action
            db.execute(
                "UPDATE companion_items SET payload=? WHERE user_id=? AND kind='action' AND id=?",
                (json.dumps(action, ensure_ascii=False), self.user_id, action_id),
            )

    def _add_action_score(self, db, action, phase, score):
        tracking = action["tracking"]
        report = UserStateReport(
            timestamp=action["updated_at"], emotion={tracking["dimension"]: score / 10}
        )
        tracking[f"{phase}_id"] = self.memory._append(
            f"action:{action['id']}:{phase}", report.to_state(), connection=db
        )

    def start_action(self, action_id, plan, score):
        with self._edit_action(action_id) as (db, action):
            if action["status"] != "pending" or action.get("tracking"):
                raise ValueError("这个小步骤已经开始记录或已经结束。")
            action["tracking"] = {**plan, "started_at": action["updated_at"]}
            if score is not None:
                self._add_action_score(db, action, "before", score)
        return action

    def review_action(self, action_id, score):
        with self._edit_action(action_id) as (db, action):
            tracking = action.get("tracking")
            if (
                not tracking
                or action["status"] == "pending"
                or tracking.get("after_id")
            ):
                raise ValueError("请先结束小步骤，每次尝试只记录一次复评。")
            tracking["reviewed_at"] = action["updated_at"]
            self._add_action_score(db, action, "after", score)
        return action

    def update_action(self, action_id, status, feedback):
        with self._edit_action(action_id) as (_, action):
            if action["status"] != "pending" and status == "pending":
                raise ValueError("已结束的小步骤不能重新打开，请新建。")
            if (
                action.get("tracking")
                and action["status"] != "pending"
                and status != action["status"]
            ):
                raise ValueError("已记录的尝试不能更换完成或跳过状态。")
            if action["status"] == "pending" and status != "pending":
                action["ended_at"] = action["updated_at"]
            action.update(status=status, feedback=feedback)
        self.event("action_updated", outcome=status)
        return action

    def save_experience(self, action_id, text, scene):
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='action' AND id=?",
                (self.user_id, action_id),
            ).fetchone()
            if not row:
                raise KeyError(action_id)
            old = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='experience' AND id=?",
                (self.user_id, action_id),
            ).fetchone()
            previous = json.loads(old[0]) if old else None
            if previous is None and json.loads(row[0])["status"] != "completed":
                raise ValueError("完成这个小步骤后，就可以记下自己的经验。")
            if previous and previous["text"] == text and previous["scene"] == scene:
                return previous
            now = utc_now()
            experience = {
                "id": action_id,
                "text": text,
                "scene": scene,
                "created_at": previous["created_at"] if previous else now,
                "updated_at": now,
            }
            db.execute(
                "INSERT OR REPLACE INTO companion_items VALUES (?, 'experience', ?, ?)",
                (self.user_id, action_id, json.dumps(experience, ensure_ascii=False)),
            )
        return experience

    def delete_experience(self, experience_id):
        with self.memory._connect() as db:
            db.execute(
                "DELETE FROM companion_items WHERE user_id=? AND kind='experience' AND id=?",
                (self.user_id, experience_id),
            )

    def create_action(
        self, text=None, turn_id=None, *, experience_id=None, plan=None, synthetic=False
    ):
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if experience_id is not None:
                row = db.execute(
                    "SELECT payload FROM companion_items WHERE user_id=? AND kind='experience' AND id=?",
                    (self.user_id, experience_id),
                ).fetchone()
                if not row:
                    raise KeyError(experience_id)
                text = json.loads(row[0])["text"]
            elif not text or not turn_id:
                raise ValueError("请提供小步骤内容和对应的回答。")
            rows = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='action'",
                (self.user_id,),
            ).fetchall()
            if any(json.loads(r[0])["status"] == "pending" for r in rows):
                raise ValueError("请先完成或跳过当前的小步骤。")
            action = {
                "id": uuid4().hex,
                "text": text,
                "turn_id": turn_id,
                "created_at": utc_now(),
                "status": "pending",
                "feedback": "unspecified",
            }
            if synthetic:
                action["synthetic"] = True
            if plan:
                action["plan"] = plan
            if experience_id is not None:
                action["experience_id"] = experience_id
            db.execute(
                "INSERT INTO companion_items VALUES (?,?,?,?)",
                (
                    self.user_id,
                    "action",
                    action["id"],
                    json.dumps(action, ensure_ascii=False),
                ),
            )
        self.event("action_created")
        return action

    def record_playback(self, turn_id, segment_id, status, scope):
        turn = self.get("turn", turn_id)
        if not turn or turn.get("scope") != scope:
            raise ValueError("Unknown conversation turn")
        segments = turn.get("sent_segments", [])
        if type(segment_id) is not int or not 0 <= segment_id < len(segments):
            raise ValueError("Unknown audio segment")
        if status not in {"completed", "failed", "silent"}:
            raise ValueError("Invalid playback status")
        if status == "completed" and not segments[segment_id]["has_audio"]:
            raise ValueError("Silent text is not completed audio")
        self.put(
            "playback",
            f"{turn_id}:{segment_id}",
            {"status": status, "timestamp": utc_now()},
        )

    def turns(self, limit=100):
        turns = self.list("turn", limit)
        receipt_ids = [
            f"{turn['id']}:{segment['id']}"
            for turn in turns
            for segment in turn.get("sent_segments", [])
        ]
        receipts = {}
        if receipt_ids:
            with self.memory._connect() as db:
                rows = db.execute(
                    "SELECT id,payload FROM companion_items WHERE user_id=? "
                    "AND kind='playback' AND id IN (SELECT value FROM json_each(?))",
                    (self.user_id, json.dumps(receipt_ids)),
                ).fetchall()
            receipts = {row["id"]: json.loads(row["payload"]) for row in rows}
        return self._with_playback(turns, receipts)

    @staticmethod
    def _with_playback(turns, receipts):
        for turn in turns:
            for segment in turn.get("sent_segments", []):
                receipt = receipts.get(f"{turn['id']}:{segment['id']}")
                segment["playback"] = receipt["status"] if receipt else "unconfirmed"
            audio = [s for s in turn.get("sent_segments", []) if s["has_audio"]]
            if turn.get("playback") != "interrupted":
                turn["playback"] = (
                    "failed"
                    if any(
                        s.get("tts_error") or s["playback"] == "failed"
                        for s in turn.get("sent_segments", [])
                    )
                    else "completed"
                    if audio
                    and all(
                        s.get("sent") and s["playback"] == "completed" for s in audio
                    )
                    else "unconfirmed"
                )
        return turns

    def export(self):
        # One read transaction gives all collections the same SQLite snapshot.
        # No pagination limit; user ownership comes only from the bound store.
        with self.memory._connect() as db:
            db.execute("BEGIN")
            state_rows = db.execute(
                "SELECT id,history_scope,payload FROM states WHERE user_id=? "
                "ORDER BY timestamp DESC,rowid DESC",
                (self.user_id,),
            ).fetchall()
            item_rows = db.execute(
                "SELECT kind,id,payload FROM companion_items WHERE user_id=? "
                "AND kind IN ('turn','action','experience','playback','voice_preference','episode','paired_report') ORDER BY rowid DESC",
                (self.user_id,),
            ).fetchall()
        turns, actions, experiences, episodes, paired_reports, receipts = [], [], [], [], [], {}
        voice_preference = None
        for row in item_rows:
            payload = json.loads(row["payload"])
            if row["kind"] == "turn":
                turns.append(payload)
            elif row["kind"] == "action":
                actions.append(payload)
            elif row["kind"] == "experience":
                experiences.append(payload)
            elif row["kind"] == "episode":
                episodes.append(payload)
            elif row["kind"] == "paired_report":
                paired_reports.append(payload)
            elif row["kind"] == "voice_preference":
                voice_preference = payload
            else:
                receipts[row["id"]] = payload
        return {
            "schema_version": 1,
            "exported_at": utc_now(),
            "user_id": self.user_id,
            "states": [
                {
                    "id": row["id"],
                    "history_scope": row["history_scope"],
                    "state": json.loads(row["payload"]),
                }
                for row in state_rows
            ],
            "turns": self._with_playback(turns, receipts),
            "actions": actions,
            "experiences": experiences,
            "episodes": episodes,
            "paired_reports": paired_reports,
            "voice_preference": voice_preference,
        }

    def create_episode(
        self,
        *,
        scene: str,
        event_summary: str,
        user_quote: str,
        cognitive_pattern: str | None = None,
        emotion_dimensions: list[str] | None = None,
        coping_method: str | None = None,
        action_id: str | None = None,
        before_record_id: str | None = None,
        after_record_id: str | None = None,
        provenance: dict | None = None,
        synthetic: bool = False,
    ) -> dict:
        now = utc_now()
        episode_id = uuid4().hex
        episode = {
            "id": episode_id,
            "created_at": now,
            "updated_at": now,
            "scene": scene,
            "event_summary": event_summary,
            "user_quote": user_quote,
            "cognitive_pattern": cognitive_pattern,
            "emotion_dimensions": list(emotion_dimensions or []),
            "coping_method": coping_method,
            "action_id": action_id,
            "before_record_id": before_record_id,
            "after_record_id": after_record_id,
            "provenance": provenance
            or {"source_type": "user_entry", "recorded_at": now},
            "synthetic": bool(synthetic),
        }
        return self.put("episode", episode_id, episode)

    def _resolve_episode_scores(self, db, episode: dict) -> dict:
        resolved = dict(episode)
        before_id = episode.get("before_record_id")
        after_id = episode.get("after_record_id")
        dim = (episode.get("emotion_dimensions") or [None])[0]
        if episode.get("action_id") and not (before_id and after_id):
            act_row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='action' AND id=?",
                (self.user_id, episode["action_id"]),
            ).fetchone()
            if act_row:
                tracking = json.loads(act_row[0]).get("tracking") or {}
                before_id = before_id or tracking.get("before_id")
                after_id = after_id or tracking.get("after_id")
                dim = dim or tracking.get("dimension")

        before_val = after_val = None
        if before_id and after_id and dim:
            b_row = db.execute(
                "SELECT payload FROM states WHERE user_id=? AND id=?",
                (self.user_id, before_id),
            ).fetchone()
            a_row = db.execute(
                "SELECT payload FROM states WHERE user_id=? AND id=?",
                (self.user_id, after_id),
            ).fetchone()
            if b_row and a_row:
                b_raw = json.loads(b_row[0]).get("emotion", {}).get(dim)
                a_raw = json.loads(a_row[0]).get("emotion", {}).get(dim)
                if b_raw is not None and a_raw is not None:
                    before_val = round(b_raw * 10, 2)
                    after_val = round(a_raw * 10, 2)
        resolved["score_dimension"] = dim if (before_val is not None and after_val is not None) else None
        resolved["before_score"] = before_val
        resolved["after_score"] = after_val
        resolved["score_diff"] = (
            round(after_val - before_val, 2)
            if (before_val is not None and after_val is not None)
            else None
        )
        return resolved

    def list_episodes(self, limit: int = 100) -> list[dict]:
        items = self.list("episode", limit=limit)
        with self.memory._connect() as db:
            return [self._resolve_episode_scores(db, item) for item in items]

    def _sync_turn_episode_snapshots(
        self, db, episode_id: str, updated_episode: dict | None
    ) -> None:
        rows = db.execute(
            "SELECT id, payload FROM companion_items WHERE user_id=? AND kind='turn'",
            (self.user_id,),
        ).fetchall()

        def _rewrite_list(items):
            if not isinstance(items, list):
                return items, False
            changed = False
            next_items = []
            for entry in items:
                eid = entry.get("id") if isinstance(entry, dict) else entry
                if eid == episode_id:
                    changed = True
                    if updated_episode is not None and isinstance(entry, dict):
                        synced = dict(entry)
                        for key in (
                            "scene",
                            "event_summary",
                            "user_quote",
                            "cognitive_pattern",
                            "emotion_dimensions",
                            "coping_method",
                            "updated_at",
                        ):
                            if key in updated_episode:
                                synced[key] = updated_episode[key]
                        next_items.append(synced)
                else:
                    next_items.append(entry)
            return next_items, changed

        for row in rows:
            payload = json.loads(row["payload"])
            dirty = False
            if "recalled_episodes" in payload:
                rewritten, changed = _rewrite_list(payload["recalled_episodes"])
                if changed:
                    payload["recalled_episodes"] = rewritten
                    dirty = True
            trace = payload.get("trace")
            if isinstance(trace, dict) and "recalled_episodes" in trace:
                rewritten, changed = _rewrite_list(trace["recalled_episodes"])
                if changed:
                    trace["recalled_episodes"] = rewritten
                    dirty = True
            if dirty:
                db.execute(
                    "UPDATE companion_items SET payload=? WHERE user_id=? AND kind='turn' AND id=?",
                    (json.dumps(payload, ensure_ascii=False), self.user_id, row["id"]),
                )

    def update_episode(self, episode_id: str, changes: dict) -> dict | None:
        allowed = {
            "scene",
            "event_summary",
            "user_quote",
            "cognitive_pattern",
            "emotion_dimensions",
            "coping_method",
        }
        filtered = {k: v for k, v in changes.items() if k in allowed}
        if not filtered:
            raise ValueError("No valid episode fields to update")
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT payload FROM companion_items WHERE user_id=? AND kind='episode' AND id=?",
                (self.user_id, episode_id),
            ).fetchone()
            if not row:
                return None
            payload = {**json.loads(row[0]), **filtered, "updated_at": utc_now()}
            db.execute(
                "UPDATE companion_items SET payload=? WHERE user_id=? AND kind='episode' AND id=?",
                (json.dumps(payload, ensure_ascii=False), self.user_id, episode_id),
            )
            resolved = self._resolve_episode_scores(db, payload)
            self._sync_turn_episode_snapshots(db, episode_id, resolved)
            return resolved

    def delete_episode(self, episode_id: str) -> bool:
        with self.memory._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(
                "DELETE FROM companion_items WHERE user_id=? AND kind='episode' AND id=?",
                (self.user_id, episode_id),
            ).rowcount
            if count > 0:
                self._sync_turn_episode_snapshots(db, episode_id, None)
        return count > 0

    def retrieve_relevant_episodes(
        self,
        query_text: str,
        observed_dimensions: list[str] | None = None,
        *,
        scene: str | None = None,
        top_k: int = 2,
        min_score: float = 0.28,
        min_shared_bigrams: int = 2,
    ) -> list[dict]:
        episodes = self.list_episodes(limit=200)
        scored = []
        dims = list(observed_dimensions or [])
        for ep in episodes:
            rel, shared = score_episode_relevance(query_text, dims, ep, query_scene=scene)
            if rel >= min_score and shared >= min_shared_bigrams:
                scored.append({**ep, "relevance": rel})
        scored.sort(key=lambda x: (x["relevance"], x.get("updated_at", "")), reverse=True)
        return scored[:top_k]


def companion_for(agent):
    memory = getattr(agent, "_psychological_memory", None)
    if not isinstance(memory, SqlitePsychologicalMemoryService):
        if agent is not None and hasattr(agent, "companion"):
            agent.companion = None
        return None
    cached = getattr(agent, "companion", None)
    if not (
        isinstance(cached, CompanionStore)
        and cached.memory is memory
        and cached.user_id == memory.user_id
    ):
        agent.companion = CompanionStore(memory)
    return agent.companion
