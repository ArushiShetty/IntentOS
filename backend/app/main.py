"""IntentOS FastAPI application with universal 4-service routes and timing instrumentation."""
from __future__ import annotations

import csv
import io
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth import (
    ActorContext,
    authenticate_request,
    is_dev_auth_enabled,
    is_production_mode,
    issue_dev_token,
    require_write_role,
)
from app.executor import acknowledge_ui_actions, execute_run
from app.intent import (
    IntentContextInput,
    StructuredIntent,
    interpret_intent,
    previous_calendar_month_bounds,
    report_csv_path,
)
from app.ratelimit import SlidingWindowRateLimiter
from app.registry import build_workflow_plan, compute_plan_hash
from app.repository import DuplicateTicketError, Repository
from app.supabase_repo import SupabaseRepository, is_supabase_configured

load_dotenv()

DEFAULT_ORIGINS = 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173'
MAX_CSV_ROWS = 20_000


def _parse_origins(raw: str | None) -> list[str]:
    value = (raw or '').strip() or DEFAULT_ORIGINS
    return [origin.strip() for origin in value.split(',') if origin.strip()]


def _utc_report_bound(value: str) -> datetime:
    try:
        point = datetime.fromisoformat(value)
    except ValueError:
        # Older stored report URLs emitted a bare plus sign in UTC offsets.
        timestamp, separator, offset = value.rpartition(' ')
        if not separator or 'T' not in timestamp or len(offset) != 5 or offset[2] != ':':
            raise
        point = datetime.fromisoformat(f'{timestamp}+{offset}')
    return (point.replace(tzinfo=timezone.utc) if point.tzinfo is None else point).astimezone(timezone.utc)


def _csv_cell(value: str) -> str:
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')) else value


class HealthResponse(BaseModel):
    status: str
    phase: str
    execution_enabled: bool
    auth_mode: str
    database_backend: str
    production_mode: bool


class DevLoginRequest(BaseModel):
    user_id: str
    workspace_id: str | None = None


class CreateTicketRequest(BaseModel):
    transaction_id: str
    summary: str = Field(min_length=3, max_length=280)


class UpdateTicketStatusRequest(BaseModel):
    status: Literal['open', 'resolved']


class InterpretRequest(BaseModel):
    text: str
    context: IntentContextInput = Field(default_factory=IntentContextInput)


class PlanRunRequest(BaseModel):
    intent: StructuredIntent
    context: IntentContextInput = Field(default_factory=IntentContextInput)
    auto_execute_readonly: bool = False
    simulate_transient_failure: bool = False


class ExecuteRunRequest(BaseModel):
    idempotency_key: str | None = None
    simulate_transient_failure: bool = False


class UiAckRequest(BaseModel):
    confirmed_actions: list[str]
    route: str
    selected_transaction_id: str | None = None
    detail_open: bool = False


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

    rate_limiter = SlidingWindowRateLimiter(max_requests=180, window_seconds=60)
    app = FastAPI(title='IntentOS', version='0.6.0')
    app.state.repo = repo
    app.state.db_backend = db_backend
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_parse_origins(os.getenv('FRONTEND_ORIGIN')),
        allow_methods=['GET', 'POST', 'PATCH', 'OPTIONS'],
        allow_headers=['Authorization', 'Content-Type', 'X-Workspace-Id'],
        expose_headers=['X-IntentOS-Timing-Ms', 'Retry-After'],
    )

    @app.middleware('http')
    async def timing_and_ratelimit_middleware(request: Request, call_next):
        if request.method in ('POST', 'PATCH') and not request.url.path.startswith('/auth/'):
            client_ip = request.client.host if request.client else 'unknown'
            allowed, retry_after = rate_limiter.allow(f'{client_ip}:{request.url.path}')
            if not allowed:
                from fastapi.responses import JSONResponse
                return JSONResponse(
                    status_code=429,
                    content={'detail': 'Rate limit exceeded. Please retry shortly.'},
                    headers={'Retry-After': str(retry_after)},
                )
        t0 = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        response.headers['X-IntentOS-Timing-Ms'] = str(elapsed_ms)
        return response

    def get_actor(
        authorization: str | None = Header(default=None),
        x_workspace_id: str | None = Header(default=None),
    ) -> ActorContext:
        return authenticate_request(repo, authorization=authorization, x_workspace_id=x_workspace_id)

    @app.get('/health', response_model=HealthResponse)
    def health() -> HealthResponse:
        production = is_production_mode()
        if production and (
            db_backend != 'supabase_postgres'
            or not (os.getenv('SUPABASE_PUBLISHABLE_KEY') or '').strip()
            or not (os.getenv('FRONTEND_ORIGIN') or '').strip()
        ):
            raise HTTPException(status_code=503, detail='Production authentication, database, or frontend origin is missing.')
        return HealthResponse(
            status='ok',
            phase='operational',
            execution_enabled=True,
            auth_mode='dev_fallback' if is_dev_auth_enabled() else 'supabase_jwt',
            database_backend=db_backend,
            production_mode=production,
        )

    # --- Auth ---

    @app.get('/auth/demo-users')
    def list_demo_users() -> dict[str, Any]:
        if not is_dev_auth_enabled():
            return {'dev_auth_enabled': False, 'users': []}
        return {'dev_auth_enabled': True, 'users': repo.list_demo_users()}

    @app.post('/auth/dev-login')
    def dev_login(body: DevLoginRequest) -> dict[str, Any]:
        if not is_dev_auth_enabled():
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='Dev login disabled.')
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

    # --- Overview ---

    @app.get('/overview')
    def get_overview(
        days: int = Query(default=180, ge=1, le=365),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        return repo.get_overview_metrics(actor.workspace_id, days=days)

    # --- Payments ---

    @app.get('/transactions')
    def list_transactions(
        status_filter: str | None = Query(default=None, alias='status'),
        from_iso: str | None = Query(default=None, alias='from'),
        to_iso: str | None = Query(default=None, alias='to'),
        search: str | None = Query(default=None, max_length=256, pattern=r'^[^\x00]*$'),
        unresolved_only: bool = Query(default=False),
        min_amount_minor: int | None = Query(default=None, ge=0),
        max_amount_minor: int | None = Query(default=None, ge=0),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        items, total_count = repo.list_transactions_with_count(
            actor.workspace_id,
            status=status_filter,
            from_iso=from_iso,
            to_iso=to_iso,
            search=search,
            unresolved_only=unresolved_only,
            min_amount_minor=min_amount_minor,
            max_amount_minor=max_amount_minor,
            limit=limit,
            offset=offset,
        )
        return {
            'workspace_id': actor.workspace_id,
            'items': items,
            'total_count': total_count,
            'limit': limit,
            'offset': offset,
        }

    @app.get('/transactions/{transaction_id}')
    def get_transaction(transaction_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        item = repo.get_transaction(actor.workspace_id, transaction_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Transaction not found in authorized workspace.')
        return item

    # --- Support ---

    @app.get('/tickets')
    def list_tickets(
        status_filter: str | None = Query(default=None, alias='status'),
        search: str | None = Query(default=None, max_length=256, pattern=r'^[^\x00]*$'),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        items = repo.list_tickets(actor.workspace_id, status=status_filter, search=search, limit=limit, offset=offset)
        return {'workspace_id': actor.workspace_id, 'items': items, 'limit': limit, 'offset': offset}

    def _record_manual_audit(actor: ActorContext, action: str, target_id: str, summary: str, detail: dict[str, Any]) -> None:
        """Persist manual business mutations in the unified audit trail."""
        now_iso = datetime.now(timezone.utc).isoformat()
        intent_payload = {
            'raw_text': summary,
            'objective': action,
            'target_service': 'tickets',
            'parser_source': 'manual_ui',
        }
        plan_payload = {
            'status': 'planned',
            'steps': [{'name': action, 'label': summary, 'action_type': 'business', 'cost': 1}],
            'total_cost': 1,
            'requires_approval': False,
        }
        run = repo.create_run(
            workspace_id=actor.workspace_id,
            actor_id=actor.user_id,
            intent=intent_payload,
            plan=plan_payload,
            plan_hash=compute_plan_hash(plan_payload),
            status='completed',
            expires_at=now_iso,
        )
        repo.finish_run(actor.workspace_id, run['id'], 'completed', {'target_id': target_id, **detail})
        repo.add_run_event(run['id'], action, 'server_verified', {'layer': 'server_data', **detail})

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
        _record_manual_audit(
            actor,
            'manual_create_ticket',
            verified['id'],
            f'Manual ticket created for {tx["reference"]}',
            {'ticket_id': verified['id'], 'transaction_reference': tx['reference']},
        )
        return {'ticket': verified, 'verified': True}

    @app.patch('/tickets/{ticket_id}')
    def update_ticket(
        ticket_id: str,
        body: UpdateTicketStatusRequest,
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        require_write_role(actor)
        updated = repo.update_ticket_status(actor.workspace_id, ticket_id, body.status)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Ticket not found in workspace.')
        _record_manual_audit(
            actor,
            'manual_update_ticket',
            updated['id'],
            f'Manual ticket status updated to {body.status}',
            {'ticket_id': updated['id'], 'status': body.status},
        )
        return {'ticket': updated, 'verified': True}

    # --- Products ---

    @app.get('/products')
    def list_products(
        category: str | None = Query(default=None, max_length=128, pattern=r'^[^\x00]*$'),
        max_price_minor: int | None = Query(default=None, ge=0),
        availability: str | None = Query(default=None),
        search: str | None = Query(default=None, max_length=256, pattern=r'^[^\x00]*$'),
        sort_by: str = Query(default='price_asc'),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        items = repo.list_products(
            actor.workspace_id,
            category=category,
            max_price_minor=max_price_minor,
            availability=availability,
            search=search,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )
        return {'workspace_id': actor.workspace_id, 'items': items, 'limit': limit, 'offset': offset}

    @app.get('/products/{product_id}')
    def get_product(product_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        item = repo.get_product(actor.workspace_id, product_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Product not found in authorized workspace.')
        return item

    # --- Reports ---

    def _resolve_report_bounds(
        from_iso: str | None,
        to_iso: str | None,
        days: int | None,
    ) -> tuple[str, str, str]:
        if from_iso is not None or to_iso is not None:
            if not from_iso or not to_iso or days is not None:
                raise HTTPException(status_code=422, detail='Provide both report dates, or use days on its own.')
            try:
                start, end = _utc_report_bound(from_iso), _utc_report_bound(to_iso)
            except (ValueError, OverflowError) as exc:
                raise HTTPException(status_code=422, detail='Report dates must be valid ISO dates or timestamps.') from exc
            if start >= end:
                raise HTTPException(status_code=422, detail='Report start date must be before the exclusive end date.')
            end_day = (end - timedelta(microseconds=1)).date()
            return start.isoformat(), end.isoformat(), f'{start.date()} to {end_day}'
        if days is not None:
            end_dt = datetime.now(timezone.utc)
            start_dt = end_dt - timedelta(days=days)
            return start_dt.isoformat(), end_dt.isoformat(), f'Last {days} days'
        return previous_calendar_month_bounds()

    @app.get('/reports/monthly')
    def get_monthly_report(
        from_iso: str | None = Query(default=None, alias='from'),
        to_iso: str | None = Query(default=None, alias='to'),
        days: int | None = Query(default=None, ge=1, le=365),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        date_from, date_to, period_label = _resolve_report_bounds(from_iso, to_iso, days)
        summary = repo.get_monthly_report_summary(actor.workspace_id, date_from, date_to)
        return {
            'date_from': date_from,
            'date_to': date_to,
            'period_label': period_label,
            'total_transactions': summary.get('total_transactions', 0),
            'total_amount_minor': summary.get('total_amount_minor', 0),
            'succeeded_amount_minor': summary.get('succeeded_amount_minor', 0),
            'failed_amount_minor': summary.get('failed_amount_minor', 0),
            'currency': 'INR',
            'status_breakdown': summary.get('status_breakdown', {}),
            'failure_codes': summary.get('failure_codes', {}),
            'csv_path': report_csv_path(date_from, date_to),
        }

    @app.get('/reports/monthly.csv')
    def download_monthly_csv(
        from_iso: str | None = Query(default=None, alias='from'),
        to_iso: str | None = Query(default=None, alias='to'),
        days: int | None = Query(default=None, ge=1, le=365),
        actor: ActorContext = Depends(get_actor),
    ) -> StreamingResponse:
        date_from, date_to, _ = _resolve_report_bounds(from_iso, to_iso, days)
        txs, count = repo.list_transactions_with_count(actor.workspace_id, from_iso=date_from, to_iso=date_to, limit=200)
        if count > MAX_CSV_ROWS:
            raise HTTPException(status_code=422, detail=f'This export exceeds {MAX_CSV_ROWS:,} rows. Select a smaller date range.')
        while len(txs) < count:
            batch, observed_count = repo.list_transactions_with_count(
                actor.workspace_id, from_iso=date_from, to_iso=date_to, limit=200, offset=len(txs),
            )
            if observed_count > MAX_CSV_ROWS or len(txs) + len(batch) > MAX_CSV_ROWS:
                raise HTTPException(status_code=422, detail=f'This export exceeds {MAX_CSV_ROWS:,} rows. Select a smaller date range.')
            if observed_count != count or not batch:
                raise HTTPException(status_code=409, detail='Report data changed during export. Generate the report again and retry.')
            txs.extend(batch)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['reference', 'customer_label', 'amount_minor', 'amount_inr', 'currency', 'status', 'failure_code', 'ticket_status', 'created_at'])
        for tx in txs:
            writer.writerow([
                _csv_cell(tx['reference']),
                _csv_cell(tx['customer_label']),
                tx['amount_minor'],
                f"{tx['amount_minor'] / 100:.2f}",
                tx['currency'],
                tx['status'],
                _csv_cell(tx.get('failure_code') or ''),
                tx.get('ticket_status') or 'none',
                tx['created_at'],
            ])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type='text/csv',
            headers={'Content-Disposition': f'attachment; filename="intentos-report-{date_from[:10]}.csv"'},
        )

    # --- Intent, Planning & Execution ---

    @app.post('/intents/interpret')
    def interpret(body: InterpretRequest, actor: ActorContext = Depends(get_actor)) -> StructuredIntent:
        return interpret_intent(
            body.text,
            body.context,
            repo,
            actor.workspace_id,
            actor_user_id=actor.user_id,
            actor_role=actor.role,
        )

    @app.post('/runs/plan')
    def plan_run(body: PlanRunRequest, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        plan_payload = build_workflow_plan(body.intent, body.context, actor.role, repo, actor.workspace_id)
        plan_hash = compute_plan_hash(plan_payload)
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()

        if plan_payload['status'] == 'no_op_satisfied':
            run_status = 'completed'
        elif plan_payload['status'] in ('blocked_permission', 'unsupported', 'clarification_required', 'no_path'):
            run_status = 'blocked'
        else:
            run_status = 'planned'

        run = repo.create_run(
            workspace_id=actor.workspace_id,
            actor_id=actor.user_id,
            intent=body.intent.model_dump(),
            plan=plan_payload,
            plan_hash=plan_hash,
            status=run_status,
            expires_at=expires_at,
        )
        if plan_payload['status'] == 'no_op_satisfied':
            noop_tx = None
            noop_ticket = None
            if body.intent.objective in ('investigate_payment', 'open_linked_ticket') and plan_payload.get('target_transaction_ids'):
                tx_id = plan_payload['target_transaction_ids'][0]
                noop_tx = repo.get_transaction(actor.workspace_id, tx_id)
                noop_ticket = repo.get_ticket_by_transaction(actor.workspace_id, tx_id) if noop_tx else None
            run = repo.finish_run(
                actor.workspace_id,
                run['id'],
                'completed',
                {
                    'objective': body.intent.objective,
                    'unresolved_found': 0,
                    'created_tickets': [],
                    'verified_ticket_ids': [],
                    'message': plan_payload['reason'],
                    'excluded_summary': plan_payload.get('excluded_summary', {}),
                    **({'transaction': noop_tx, 'related_ticket': noop_ticket} if noop_tx else {}),
                },
            )

        ev = repo.add_run_event(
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

        if body.auto_execute_readonly and run_status == 'planned' and not plan_payload['requires_approval']:
            return execute_run(
                run_id=run['id'],
                actor=actor,
                repo=repo,
                simulate_transient_failure=body.simulate_transient_failure,
                preloaded_run=run,
            )

        return {'run': run, 'events': [ev]}

    @app.post('/runs/{run_id}/approve')
    def approve_run(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        require_write_role(actor)
        existing = repo.get_run(actor.workspace_id, run_id)
        if not existing or (actor.role != 'admin' and existing['actor_id'] != actor.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')
        if existing['status'] != 'planned':
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f'Run cannot be approved from status "{existing["status"]}".',
            )
        approved = repo.approve_run(actor.workspace_id, run_id, actor.user_id)
        if not approved:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Run approval failed.')
        repo.add_run_event(run_id, 'approve', 'approved', {'approved_by': actor.email or actor.user_id, 'role': actor.role})
        return {'run': approved, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    @app.post('/runs/{run_id}/approve-and-execute')
    def approve_and_execute_run(
        run_id: str,
        body: ExecuteRunRequest = ExecuteRunRequest(),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        require_write_role(actor)
        existing = repo.get_run(actor.workspace_id, run_id)
        if not existing or (actor.role != 'admin' and existing['actor_id'] != actor.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')
        if existing['status'] == 'planned':
            approved = repo.approve_run(actor.workspace_id, run_id, actor.user_id)
            if not approved:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='Run approval failed.')
            repo.add_run_event(run_id, 'approve', 'approved', {'approved_by': actor.email or actor.user_id, 'role': actor.role})
        return execute_run(
            run_id=run_id,
            actor=actor,
            repo=repo,
            idempotency_key=body.idempotency_key,
            simulate_transient_failure=body.simulate_transient_failure,
        )

    @app.post('/runs/{run_id}/cancel')
    def cancel_run(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        existing = repo.get_run(actor.workspace_id, run_id)
        if not existing or (actor.role != 'admin' and existing['actor_id'] != actor.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')
        if existing['status'] != 'planned':
            return {'run': existing, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}
        cancelled = repo.finish_run(
            actor.workspace_id,
            run_id,
            'cancelled',
            {'objective': existing['intent'].get('objective'), 'message': 'Approval cancelled by user. No writes executed.'},
            expected_status='planned',
        )
        if cancelled is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail='The workflow changed before it could be cancelled.')
        repo.add_run_event(run_id, 'cancel', 'cancelled', {'cancelled_by': actor.email or actor.user_id})
        return {'run': cancelled, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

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

    @app.post('/runs/{run_id}/ui-ack')
    def ui_ack(
        run_id: str,
        body: UiAckRequest,
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        return acknowledge_ui_actions(
            run_id=run_id,
            actor=actor,
            repo=repo,
            confirmed_actions=body.confirmed_actions,
            route=body.route,
            selected_transaction_id=body.selected_transaction_id,
            detail_open=body.detail_open,
        )

    @app.get('/workspace/members')
    def list_members(actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        if actor.role == 'admin':
            members = repo.list_workspace_members(actor.workspace_id)
        else:
            members = [{'user_id': actor.user_id, 'email': actor.email, 'name': actor.name, 'role': actor.role}]
        return {'workspace_id': actor.workspace_id, 'items': members}

    @app.get('/runs')
    def list_runs(
        status_filter: str | None = Query(default=None, alias='status'),
        scope: str | None = Query(default=None),
        actor_filter: str | None = Query(default=None, alias='actor_id'),
        source: str | None = Query(default=None),
        objective: str | None = Query(default=None),
        search: str | None = Query(default=None, max_length=256, pattern=r'^[^\x00]*$'),
        from_iso: str | None = Query(default=None, alias='from'),
        to_iso: str | None = Query(default=None, alias='to'),
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        actor: ActorContext = Depends(get_actor),
    ) -> dict[str, Any]:
        # Admins see workspace-wide audit history (and can filter to self or specific members); operators and viewers see only their own runs.
        if actor.role != 'admin':
            actor_scope: str | None = actor.user_id
            effective_scope = 'self'
        elif scope == 'self':
            actor_scope = actor.user_id
            effective_scope = 'self'
        else:
            actor_scope = actor_filter or None
            effective_scope = 'workspace'

        items, total_count = repo.list_runs_with_count(
            actor.workspace_id,
            actor_id=actor_scope,
            status=status_filter,
            source=source,
            objective=objective,
            search=search,
            from_iso=from_iso,
            to_iso=to_iso,
            limit=limit,
            offset=offset,
        )
        return {
            'workspace_id': actor.workspace_id,
            'scope': effective_scope,
            'items': items,
            'total_count': total_count,
            'limit': limit,
            'offset': offset,
        }

    @app.get('/runs/{run_id}')
    def get_run(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        run = repo.get_run(actor.workspace_id, run_id)
        if not run or (actor.role != 'admin' and run['actor_id'] != actor.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')
        return {'run': run, 'events': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    @app.get('/runs/{run_id}/events')
    def get_run_events(run_id: str, actor: ActorContext = Depends(get_actor)) -> dict[str, Any]:
        run = repo.get_run(actor.workspace_id, run_id)
        if not run or (actor.role != 'admin' and run['actor_id'] != actor.user_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Run not found in authorized scope.')
        return {'run_id': run_id, 'items': repo.list_run_events(actor.workspace_id, run_id, verify_ownership=False)}

    return app


app = create_app()
