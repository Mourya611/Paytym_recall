"""FastAPI routes exposing the WorkElate Renewal backend service."""
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query

from backend.app.models.schemas import (
    AgreementResponse,
    ApprovalsResponse,
    AssistantChatRequest,
    AssistantChatResponse,
    AssistantConversationDetail,
    AssistantConversationSummary,
    DashboardResponse,
    DatasetInfo,
    DatasetSelectRequest,
    EvidenceRecordView,
    EvidenceResponse,
    FollowupResponse,
    HealthResponse,
    NextActionResponse,
    PricingResponse,
    QuestionSummary,
    ReplayDuplicateRequest,
    ReplayDuplicateResponse,
    ReplayEvaluateRequest,
    ReplayEvaluateResponse,
    ReplayTaskResponse,
)
from backend.app.services.assistant_service import ConversationalAssistantService
from backend.app.services.workspace import (
    DatasetNotFoundError,
    EvidenceAccessDeniedError,
    QuestionNotFoundError,
    RenewalWorkspaceService,
    TaskNotFoundError,
)


def create_router(
    service: RenewalWorkspaceService,
    assistant: Optional[ConversationalAssistantService] = None,
) -> APIRouter:
    router = APIRouter(prefix="/api")
    assistant_svc = assistant or ConversationalAssistantService(service)

    @router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return service.get_health()

    @router.get("/datasets", response_model=List[DatasetInfo])
    def list_datasets() -> List[DatasetInfo]:
        return service.list_datasets()

    @router.post("/datasets/select", response_model=DatasetInfo)
    def select_dataset(payload: DatasetSelectRequest) -> DatasetInfo:
        try:
            return service.select_dataset(payload.size)
        except DatasetNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/questions", response_model=List[QuestionSummary])
    def list_questions(
        task_id: Optional[str] = Query(default=None),
        granted_only: bool = Query(default=False),
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> List[QuestionSummary]:
        return service.list_questions(task_id=task_id, granted_only=granted_only, limit=limit)

    @router.get("/dashboard/{question_id}", response_model=DashboardResponse)
    def get_dashboard(question_id: str) -> DashboardResponse:
        try:
            return service.get_dashboard(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/agreement/{question_id}", response_model=AgreementResponse)
    def get_agreement(question_id: str) -> AgreementResponse:
        try:
            return service.get_agreement(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/pricing/{question_id}", response_model=PricingResponse)
    def get_pricing(question_id: str) -> PricingResponse:
        try:
            return service.get_pricing(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/approvals/{question_id}", response_model=ApprovalsResponse)
    def get_approvals(question_id: str) -> ApprovalsResponse:
        try:
            return service.get_approvals(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/followups/{question_id}", response_model=FollowupResponse)
    def get_followups(question_id: str) -> FollowupResponse:
        try:
            return service.get_followups(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/next-action/{question_id}", response_model=NextActionResponse)
    def get_next_action(question_id: str) -> NextActionResponse:
        try:
            return service.get_next_action(question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/evidence/{question_id}", response_model=EvidenceResponse)
    def get_evidence(
        question_id: str,
        record_type: Optional[str] = Query(default=None),
        status: Optional[str] = Query(default=None),
        search: Optional[str] = Query(default=None),
    ) -> EvidenceResponse:
        try:
            return service.get_evidence(question_id, record_type=record_type, status=status, search=search)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/evidence/{question_id}/record/{record_id}", response_model=EvidenceRecordView)
    def get_evidence_record(question_id: str, record_id: str) -> EvidenceRecordView:
        try:
            return service.get_evidence_record(question_id, record_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except EvidenceAccessDeniedError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @router.get("/replay/{task_id}", response_model=ReplayTaskResponse)
    def get_replay_task(task_id: str) -> ReplayTaskResponse:
        try:
            return service.get_replay_task(task_id)
        except TaskNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/replay/evaluate", response_model=ReplayEvaluateResponse)
    def evaluate_replay(payload: ReplayEvaluateRequest) -> ReplayEvaluateResponse:
        try:
            return service.evaluate_replay(payload.question_id, payload.previous_question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/replay/duplicate", response_model=ReplayDuplicateResponse)
    def duplicate_replay(payload: ReplayDuplicateRequest) -> ReplayDuplicateResponse:
        try:
            return service.replay_duplicate(payload.question_id)
        except QuestionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/replay/reset", response_model=DatasetInfo)
    def reset_replay() -> DatasetInfo:
        return service.reset_simulation()

    @router.get("/performance")
    def get_performance():
        return service.get_performance()

    @router.post("/assistant/chat", response_model=AssistantChatResponse)
    def assistant_chat(payload: AssistantChatRequest) -> AssistantChatResponse:
        try:
            return assistant_svc.chat(payload)
        except (QuestionNotFoundError, DatasetNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/assistant/conversations", response_model=List[AssistantConversationSummary])
    def list_conversations() -> List[AssistantConversationSummary]:
        return assistant_svc.list_conversations()

    @router.get("/assistant/conversations/{conversation_id}", response_model=AssistantConversationDetail)
    def get_conversation(conversation_id: str) -> AssistantConversationDetail:
        return assistant_svc.get_conversation(conversation_id)

    @router.delete("/assistant/conversations/{conversation_id}")
    def delete_conversation(conversation_id: str):
        assistant_svc.clear_conversation(conversation_id)
        return {"deleted": True, "conversation_id": conversation_id}

    return router
