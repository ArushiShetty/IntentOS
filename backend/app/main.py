"""IntentOS FastAPI application — Phase 2/3/4 MVP API."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.auth import ActorContext, authenticate_request, is_dev_auth_enabled, issue_dev_token, require_write_role
from app.executor import execute_run
from app.intent import IntentContextInput, StructuredIntent, interpret_intent
from app.registry import build_workflow_plan, compute_plan_hash
from app.repository import DuplicateTicketError, Repository
from app.supabase_repo import SupabaseRepository, is_supabase_configured

load_dotenv()

DEFAULT_ORIGINS = 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173'


def _parse_origins(raw: str | None) -> list[str]:
    """Parse comma-separated CORS origins with safe local defaults."""
    value = (raw or '').strip() or DEFAULT_ORIGINS
    return [origin.strip() for origin in value.split(',') if origin.strip()]


class HealthResponse(BaseModel):
    status: str
    phase: str
    execution_enabled: bool
    auth_mode: str
    database_backend: str


class DevLoginRequest(BaseModel):
    user_id: str
    workspace_id: str | None = None


class CreateTicketRequest(BaseModel):
    transaction_id: str
    summary: str = Field(min_length=3, max_length=280)


class InterpretRequest(BaseModel):
    text: str
    context: IntentContextInput = Field(default_factory=IntentContextInput)


class PlanRunRequest(BaseModel):
    intent: StructuredIntent
    context: IntentContextInput = Field(default_factory=IntentContextInput)


class ExecuteRunRequest(BaseModel):
    idempotency_key: str | None = None
    simulate_transient_failure: bool = False


def create_app(db_path: str | None = None) -> FastAPI:
    if db_path is None and is_supabase_configured():
        repo: Repository | SupabaseRepository = SupabaseRepository(
            supabase_url=os.environ['SUPABASE_URL'],
            service_role_key=os.environ['SUPABASE_SERVICE_ROLE_KEY'],
        )
        db_backend = 'supabase_postgres'
    else:
        repo = Repository(db_path=db_path)
        db_backend = 'sqlite_dev'

    app = FastAPI(title='IntentOS', version='0.3.0')
    app.state.repo = repo
    app.state.db_backend = db_backend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_origins(os.getenv('FRONTEND_ORIGIN')),
        allow_methods=['GET', 'POST', 'OPTIONS'],
        allow_headers=['Authorization', 'Content-Type', 'X-Workspace-Id'],
    )

    def get_actor(
        authorization: str | None = Header(default=None),
        x_workspace_id: str | None = Header(default=None),
    ) -> ActorContext:
        return authenticate_request(repo, authorization=authorization, x_workspace_id=x_workspace_id)

    @app.get('/health', response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status='ok',
            phase='live_integration',
            execution_enabled=True,
            auth_mode='dev_fallback' if is_dev_auth_enabled() else 'supabase_jwt',
            database_backend=db_backend,
        )

    # --- Auth endpoints ---

    @app.get('/auth/demo-users')
    def list_demo_users() -> dict[str, Any]:
        if not is_dev_auth_enabled():
            return {'dev_auth_enabled': False, 'users': []}
        return {'dev_auth_enabled': True, 'users': repo.list_demo_users()}

    @app.post('/auth/dev-login')
    def dev_login(body: DevLoginRequest) -> dict[str, Any]:
        if not is_dev_auth_enabled():
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Dev login disabled in Supabase mode.')
        membership = repo.get_user_membership(body.user_id, body.workspace_id)
        if not membership:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Demo user or workspace not found.')
        token = issue_dev_token(membership['id'], membership['workspace_id'])
        return {
            'access_token': token,
            'token_type': 'bearer',
            'auth_mode': 'dev_fallback',
            'user': membership,
        }

    @app.get('/auth/me')
    def me(actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        return {
            'user_id': actor.user_id,
            'email': actor.email,
            'name': actor.name,
            'workspace_id': actor.workspace_id,
            'workspace_name': actor.workspace_name,
            'role': actor.role,
            'auth_mode': actor.auth_mode,
        }

    # --- Manual Operations Endpoints ---

    @app.get('/transactions')
    def list_transactions(
        status_filter: str | None = Query(default=None, alias='status'),
        from_iso: str | None = Query(default=None, alias='from'),
        to_iso: str | None = Query(default=None, alias='to'),
        search: str | None = Query(default=None),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        items = repo.list_transactions(
            actor.workspace_id,
            status=status_filter,
            from_iso=from_iso,
            to_iso=to_iso,
            search=search,
        )
        return {'workspace_id': actor.workspace_id, 'items': items}

    @app.get('/transactions/{transaction_id}')
    def get_transaction(transaction_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        item = repo.get_transaction(actor.workspace_id, transaction_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Transaction not found in authorized workspace.')
        return item

    @app.get('/tickets')
    def list_tickets(actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        items = repo.list_tickets(actor.workspace_id)
        return {'workspace_id': actor.workspace_id, 'items': items}

    @app.post('/tickets', status_code=status.HTTP_201_CREATED)
    def create_ticket(body: CreateTicketRequest, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        require_write_role(actor)
        tx = repo.get_transaction(actor.workspace_id, body.transaction_id)
        if not tx:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Transaction not found in workspace.')
        if tx['status'] != 'failed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='Support tickets can only be opened for failed transactions.',
            )
        try:
            created = repo.create_ticket(actor.workspace_id, tx['id'], actor.user_id, body.summary.strip())
        except DuplicateTicketError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        verified = repo.get_ticket(actor.workspace_id, created['id'])
        if not verified:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail='Ticket verification read-back failed.')
        return {'ticket': verified, 'verified': True}

    # --- Intent, Planning & Execution Endpoints ---

    @app.post('/intents/interpret')
    def interpret(body: InterpretRequest, actor: ActorContext = Depends(get_actor)) -> StructuredIntent:
        return interpret_intent(body.text, body.context, repo, actor.workspace_id)

    @app.post('/runs/plan')
    def plan_run(body: PlanRunRequest, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        plan_payload = build_workflow_plan(body.intent, body.context, actor.role, repo, actor.workspace_id)
        plan_hash = compute_plan_hash(plan_payload)
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
        run_status = 'blocked' if plan_payload['status'] in ('blocked_permission', 'unsupported', 'clarification_required', 'no_path') else 'planned'
        run = repo.create_run(
            workspace_id=actor.workspace_id,
            actor_id=actor.user_id,
            intent=body.intent.model_dump(),
            plan=plan_payload,
            plan_hash=plan_hash,
            status=run_status,
            expires_at=expires_at,
        )
        repo.add_run_event(
            run['id'],
            'plan',
            run_status,
            {
                'objective': body.intent.objective,
                'step_count': len(plan_payload['steps']),
                'total_cost': plan_payload['total_cost'],
                'requires_approval': plan_payload['requires_approval'],
            },
        )
        return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run['id'])}

    @app.post('/runs/{run_id}/approve')
    def approve_run(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        require_write_role(actor)
        existing = repo.get_run(actor.workspace_id, run_id)
        if not existing:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')
        if existing['status'] != 'planned':
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f'Run cannot be approved from status "{existing["status"]}".',
            )
        approved = repo.approve_run(actor.workspace_id, run_id, actor.user_id)
        if not approved:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Run approval failed.')
        repo.add_run_event(run_id, 'approve', 'approved', {'approved_by': actor.email, 'role': actor.role})
        return {'run': approved, 'events': repo.list_run_events(actor.workspace_id, run_id)}

    @app.post('/runs/{run_id}/execute')
    def run_execute(
        run_id: str,
        body: ExecuteRunRequest = ExecuteRunRequest(),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        return execute_run(
            run_id=run_id,
            actor=actor,
            repo=repo,
            idempotency_key=body.idempotency_key,
            simulate_transient_failure=body.simulate_transient_failure,
        )

    @app.get('/runs')
    def list_runs(actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        return {'workspace_id': actor.workspace_id, 'items': repo.list_runs(actor.workspace_id)}

    @app.get('/runs/{run_id}')
    def get_run(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        run = repo.get_run(actor.workspace_id, run_id)
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')
        return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id)}

    @app.get('/runs/{run_id}/events')
    def get_run_events(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        run = repo.get_run(actor.workspace_id, run_id)
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in workspace.')
        return {'run_id': run_id, 'items': repo.list_run_events(actor.workspace_id, run_id)}

    return app


app = create_app()
