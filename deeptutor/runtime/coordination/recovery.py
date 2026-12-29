"""Leader-only recovery of turns whose owner lease has been lost."""

from __future__ import annotations

import logging
import time

from deeptutor.services.session.protocol import TurnRepository

from .protocol import RuntimeCoordinator
from .types import TurnFailureCode, TurnStatus
from deeptutor.runtime.ownership import owner_process_alive

logger = logging.getLogger(__name__)


class TurnRecoveryService:
    def __init__(
        self,
        coordinator: RuntimeCoordinator,
        repository: TurnRepository,
        worker_id: str = "",
    ) -> None:
        self.coordinator = coordinator
        self.repository = repository
        self.worker_id = worker_id
        self.backlog = 0

    async def recover_once(self) -> int:
        turn_ids = await self.coordinator.list_expired_turn_ids()
        if self.coordinator.mode == "memory":
            # A process restart loses the in-memory lease index entirely. The
            # durable active rows are then the only way to discover old turns.
            # Admission acquires its lease before inserting the row; the lease
            # check in _recover_turn protects both new and parked live turns.
            persisted = await self.repository.list_nonterminal_turns()
            candidates = set(turn_ids)
            for turn in persisted:
                turn_id = str(turn["id"])
                if await self.coordinator.get_lease(turn_id) is None:
                    candidates.add(turn_id)
            turn_ids = sorted(candidates)
        self.backlog = len(turn_ids)
        recovered = 0
        for turn_id in turn_ids:
            try:
                outcome = await self._recover_turn(turn_id)
                # An expired id can belong to a different user repository.
                # Do not globally acknowledge it until the leader finds the
                # repository that owns the turn.
                if outcome is None:
                    continue
                if outcome:
                    recovered += 1
                await self.coordinator.acknowledge_expired_turn(turn_id)
            except Exception:
                logger.exception("Failed to recover expired turn %s", turn_id)
        self.backlog = max(0, self.backlog - recovered)
        return recovered

    async def _recover_turn(self, turn_id: str) -> bool | None:
        turn = await self.repository.get_turn(turn_id)
        if turn is None:
            return None
        if turn.get("status") not in {
            TurnStatus.QUEUED.value,
            TurnStatus.RUNNING.value,
            TurnStatus.WAITING_INPUT.value,
        }:
            return False
        # Recheck at recovery time, not just when collecting expired IDs.
        # None also prevents acknowledging a candidate whose lease is live.
        if await self.coordinator.get_lease(turn_id) is not None:
            return None
        # 多进程并存时,本进程的协调器看不到其他 worker 的租约。对方进程还
        # 活着就绝不是尸体——收割会让它的事件流撞上本进程写入的终态 seq,
        # 以 "Turn event conflict" 真死(双后端 split-brain 误杀)。自动收割
        # 只动本进程自己的回合,或已确认死亡的worker的遗留行。
        owner_id = str(turn.get("owner_id") or "")
        if self.worker_id and owner_id and owner_id != self.worker_id:
            if owner_process_alive(owner_id):
                logger.debug(
                    "Skip reaping turn %s: owned by live foreign worker %s",
                    turn_id,
                    owner_id,
                )
                return None
            logger.warning(
                "Reaping turn %s owned by dead worker %s (status=%s)",
                turn_id,
                owner_id,
                turn.get("status"),
            )
        else:
            logger.warning(
                "Reaping turn %s (owner=%s, status=%s): lease absent — writing worker_lost terminal",
                turn_id,
                owner_id or "<none>",
                turn.get("status"),
            )
        # 新鲜度护栏:事件流刚写入(15s 内)的回合,worker 大概率还活着——
        # 误收割的代价(回合真死)高于多等一轮(10s 后自会重查)。
        updated_at = float(turn.get("updated_at") or 0)
        if updated_at and time.time() - updated_at < 15.0:
            logger.debug(
                "Skip reaping turn %s: journal updated %0.1fs ago — worker likely alive",
                turn_id,
                time.time() - updated_at,
            )
            return None
        token = int(turn.get("fencing_token") or 0)
        # Preserve any events still available from an expired worker before
        # allocating terminal sequence numbers from the durable journal.
        pending = await self.coordinator.read_events(turn_id)
        if pending:
            await self.repository.append_events(turn_id, pending, fencing_token=token)
        transitioned = await self.repository.transition_turn(
            turn_id,
            TurnStatus.FAILED.value,
            expected_status=str(turn["status"]),
            fencing_token=token,
            error="The worker executing this turn was lost; regenerate to retry",
            failure_code=TurnFailureCode.WORKER_LOST.value,
            retryable=True,
        )
        if not transitioned:
            return False
        # Persist first: a fresh coordinator starts at seq=1, which would
        # collide with pre-crash events and be ignored by resumed clients.
        events = await self.repository.append_events(
            turn_id,
            [
                {
                    "type": "error",
                    "source": "turn_recovery",
                    "stage": "recovery",
                    "content": "The worker executing this turn was lost; regenerate to retry",
                    "metadata": {
                        "turn_terminal": True,
                        "status": TurnStatus.FAILED.value,
                        "error_code": TurnFailureCode.WORKER_LOST.value,
                        "retryable": True,
                    },
                    "session_id": turn.get("session_id", ""),
                },
                {
                    "type": "done",
                    "source": "turn_recovery",
                    "stage": "recovery",
                    "content": "",
                    "metadata": {
                        "status": TurnStatus.FAILED.value,
                        "error_code": TurnFailureCode.WORKER_LOST.value,
                        "retryable": True,
                    },
                    "session_id": turn.get("session_id", ""),
                },
            ],
            fencing_token=token,
        )
        for event in events:
            await self.coordinator.publish_event(turn_id, event)
        return True


__all__ = ["TurnRecoveryService"]
