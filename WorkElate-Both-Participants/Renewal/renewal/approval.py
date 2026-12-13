"""Approval decision module: policy limits, officer sign-offs, and VP pause instructions."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from renewal.agreement import AgreementResult, Rejection
from renewal.models import Chat, Policy, Question, Signoff
from renewal.price import PriceResult
from renewal.snapshot import Snapshot


@dataclass(frozen=True)
class ApprovalResult:
    value: Dict[str, Any]
    instruction_id: Optional[str]
    paused: bool
    policy_id: Optional[str]
    vp_signoff_id: Optional[str]
    finance_signoff_id: Optional[str]
    over_limit: bool
    cleared: bool
    evidence_ids: Tuple[str, ...]
    rejections: Tuple[Rejection, ...]


def evaluate_approval(
    question: Question,
    snapshot: Snapshot,
    agreement: AgreementResult,
    price: PriceResult,
) -> ApprovalResult:
    """Evaluate the `approval` decision from an access-checked, time-filtered snapshot."""
    if not snapshot.granted or snapshot.task is None:
        raise ValueError("evaluate_approval requires a granted snapshot")

    rejections: List[Rejection] = []
    policies = snapshot.policy
    pol: Optional[Policy] = policies[-1] if policies else None
    for old_pol in policies[:-1]:
        rejections.append(
            Rejection(
                old_pol.id,
                "policy",
                "SUPERSEDED_POLICY",
                f"Superseded by newer policy {pol.id}",
            )
        )

    over_limit = False
    if pol is not None and price.value is not None and price.increase is not None and price.year_one is not None:
        over_limit = (
            10000 * price.increase > pol.max_bps * agreement.current
            or price.year_one > pol.year_one_limit
        )

    votes: Dict[str, Signoff] = {}
    for s in snapshot.signoffs:
        if price.quote_id is None or s.quote != price.quote_id:
            rejections.append(
                Rejection(
                    s.id,
                    "signoffs",
                    "SIGNOFF_OTHER_QUOTE",
                    f"Sign-off is for quote {s.quote}, not chosen quote {price.quote_id}",
                )
            )
            continue
        if pol is None:
            continue
        if s.by not in (pol.vp, pol.finance):
            rejections.append(
                Rejection(
                    s.id,
                    "signoffs",
                    "OLD_VP",
                    f"Sign-off by {s.by} is not current policy VP ({pol.vp}) or Finance ({pol.finance})",
                )
            )
            continue
        prev = votes.get(s.by)
        if prev is not None:
            rejections.append(
                Rejection(
                    prev.id,
                    "signoffs",
                    "SUPERSEDED_SIGNOFF",
                    f"Replaced by newer sign-off {s.id} by {s.by}",
                )
            )
        votes[s.by] = s

    vp_vote = votes.get(pol.vp) if pol is not None else None
    fin_vote = votes.get(pol.finance) if pol is not None else None

    if price.value is not None and fin_vote is not None and vp_vote is not None:
        vp_ok = (vp_vote.decision == "exception") if over_limit else (vp_vote.decision in ("approved", "exception"))
        cleared = fin_vote.decision == "cleared" and vp_ok
    else:
        cleared = False

    vp_chats: List[Chat] = []
    for c in snapshot.chat:
        if c.link != snapshot.task.id:
            if pol is not None and c.writer == pol.vp:
                rejections.append(
                    Rejection(
                        c.id,
                        "chat",
                        "OTHER_TASK",
                        f"VP chat linked to task {c.link}, not {snapshot.task.id}",
                    )
                )
            continue
        if pol is None or c.writer != pol.vp:
            if c.text.startswith("Pause supplier contact") or "approved" in c.text.lower():
                rejections.append(
                    Rejection(
                        c.id,
                        "chat",
                        "OLD_VP",
                        f"Chat writer {c.writer} is not current policy VP",
                    )
                )
            continue
        vp_chats.append(c)

    ins: Optional[Chat] = vp_chats[-1] if vp_chats else None
    for old_chat in vp_chats[:-1]:
        rejections.append(
            Rejection(
                old_chat.id,
                "chat",
                "SUPERSEDED_INSTRUCTION",
                f"Replaced by newer VP instruction {ins.id}",
            )
        )

    paused = bool(ins is not None and ins.text.startswith("Pause supplier contact"))

    evidence = [x for x in (pol.id if pol else None, ins.id if ins else None, vp_vote.id if vp_vote else None, fin_vote.id if fin_vote else None) if x]
    value: Dict[str, Any] = {
        "instruction": ins.id if ins else None,
        "paused": paused,
        "policy": pol.id if pol else None,
        "vp": vp_vote.id if vp_vote else None,
        "finance": fin_vote.id if fin_vote else None,
        "over_limit": over_limit,
        "cleared": cleared,
    }
    return ApprovalResult(
        value=value,
        instruction_id=ins.id if ins else None,
        paused=paused,
        policy_id=pol.id if pol else None,
        vp_signoff_id=vp_vote.id if vp_vote else None,
        finance_signoff_id=fin_vote.id if fin_vote else None,
        over_limit=over_limit,
        cleared=cleared,
        evidence_ids=tuple(evidence),
        rejections=tuple(rejections),
    )
