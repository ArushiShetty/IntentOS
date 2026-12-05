"""Universal structured intent interpretation: deterministic fast path + Gemini + fallback."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import urlencode
from uuid import UUID

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)


def report_csv_path(date_from: str, date_to: str) -> str:
    return '/reports/monthly.csv?' + urlencode({'from': date_from, 'to': date_to})


def previous_calendar_month_bounds(now: datetime | None = None) -> tuple[str, str, str]:
    """Return (inclusive_start_iso, exclusive_end_iso, human_label) for previous calendar month in UTC."""
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    first_this_month = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if first_this_month.month == 1:
        first_prev_month = first_this_month.replace(year=first_this_month.year - 1, month=12)
    else:
        first_prev_month = first_this_month.replace(month=first_this_month.month - 1)
    last_day_prev = first_this_month.fromordinal(first_this_month.toordinal() - 1)
    label = f'{first_prev_month.strftime("%Y-%m-%d")} to {last_day_prev.strftime("%Y-%m-%d")}'
    return first_prev_month.isoformat(), first_this_month.isoformat(), label


def current_calendar_month_bounds(now: datetime | None = None) -> tuple[str, str, str]:
    """Return (inclusive_start_iso, exclusive_end_iso, human_label) for current calendar month in UTC."""
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    first_this_month = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if first_this_month.month == 12:
        first_next_month = first_this_month.replace(year=first_this_month.year + 1, month=1)
    else:
        first_next_month = first_this_month.replace(month=first_this_month.month + 1)
    label = f'{first_this_month.strftime("%Y-%m-%d")} to {ref.strftime("%Y-%m-%d")} (MTD)'
    return first_this_month.isoformat(), first_next_month.isoformat(), label


_MONTH_NAMES = {
    'january': 1, 'jan': 1,
    'february': 2, 'feb': 2,
    'march': 3, 'mar': 3,
    'april': 4, 'apr': 4,
    'may': 5,
    'june': 6, 'jun': 6,
    'july': 7, 'jul': 7,
    'august': 8, 'aug': 8,
    'september': 9, 'sept': 9, 'sep': 9,
    'october': 10, 'oct': 10,
    'november': 11, 'nov': 11,
    'december': 12, 'dec': 12,
}


def _resolve_month_year(month_num: int, year_num: int | None = None, now: datetime | None = None) -> int:
    """Resolve the year for a calendar month when the user omits an explicit year."""
    if year_num is not None:
        return year_num
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return ref.year if month_num <= ref.month else ref.year - 1


def _extract_month_year_from_text(text: str, now: datetime | None = None) -> tuple[int, int] | None:
    """Extract (month_num, resolved_year) from explicit month mentions with or without a year."""
    m_year_first = _YEAR_BEFORE_MONTH_PATTERN.search(text)
    if m_year_first:
        return _MONTH_NAMES[m_year_first.group(2).lower()], int(m_year_first.group(1))
    m_full = _MONTH_YEAR_PATTERN.search(text)
    if m_full:
        return _MONTH_NAMES[m_full.group(1).lower()], int(m_full.group(2))
    m_month = _MONTH_ONLY_PATTERN.search(text)
    if m_month:
        month_num = _MONTH_NAMES[m_month.group(1).lower()]
        year_num = int(m_month.group(2)) if m_month.group(2) else None
        return month_num, _resolve_month_year(month_num, year_num, now=now)
    m_may = _MAY_CONTEXT_PATTERN.search(text)
    if m_may:
        yr = int(m_may.group(1)) if m_may.group(1) else None
        if yr is None:
            yr_after = re.search(r'\bmay\s+(20\d{2})\b', text, re.IGNORECASE)
            yr = int(yr_after.group(1)) if yr_after else None
        return 5, _resolve_month_year(5, yr, now=now)
    return None


def specific_calendar_month_bounds(year: int, month: int) -> tuple[str, str, str]:
    """Return (inclusive_start_iso, exclusive_end_iso, human_label) for a specific calendar month in UTC."""
    first_month = datetime(year, month, 1, tzinfo=timezone.utc)
    if month == 12:
        first_next = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        first_next = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    last_day = first_next.fromordinal(first_next.toordinal() - 1)
    label = f'{first_month.strftime("%Y-%m-%d")} to {last_day.strftime("%Y-%m-%d")}'
    return first_month.isoformat(), first_next.isoformat(), label


class ObjectiveReference(BaseModel):
    kind: Literal['payment', 'ticket']
    record_id: UUID
    observed_at: datetime


class IntentContextInput(BaseModel):
    current_view: str = 'overview'
    transaction_id: str | None = None
    transaction_reference: str | None = None
    loaded_transactions: bool = False
    context_loaded_at: str | None = None
    product_ids: list[str] = Field(default_factory=list)
    report_date_from: str | None = None
    report_date_to: str | None = None
    active_filters: dict[str, Any] = Field(default_factory=dict)
    last_created_ticket_ids: list[str] = Field(default_factory=list)
    selected_ticket_id: str | None = None
    # None preserves callers that predate the explicit reference channel.
    use_objective_reference: bool | None = None
    objective_reference: ObjectiveReference | None = None


def _parsing_context(context: IntentContextInput) -> IntentContextInput:
    if context.use_objective_reference is None:
        return context
    # These values are for language resolution only. The planner receives the original state.
    updates: dict[str, Any] = {
        'transaction_id': None,
        'transaction_reference': None,
        'selected_ticket_id': None,
    }
    if not context.use_objective_reference:
        updates.update(product_ids=[], last_created_ticket_ids=[], active_filters={}, report_date_from=None, report_date_to=None)
    reference = context.objective_reference
    if context.use_objective_reference and reference and reference.observed_at.tzinfo is not None:
        age = (datetime.now(timezone.utc) - reference.observed_at).total_seconds()
        if -5 <= age <= 900:
            key = 'transaction_id' if reference.kind == 'payment' else 'selected_ticket_id'
            updates[key] = str(reference.record_id)
    return context.model_copy(update=updates)


class GeminiIntentExtraction(BaseModel):
    """Strict schema returned by Gemini; never includes SQL or executable code."""

    objective: Literal[
        'investigate_payment',
        'filter_payments',
        'triage_failed_payments',
        'open_linked_ticket',
        'list_tickets',
        'resolve_ticket',
        'monthly_report',
        'compare_products',
        'query_activity',
        'unsupported',
    ]
    target_service: Literal['transactions', 'products', 'tickets', 'reports', 'history', 'unknown'] = 'unknown'
    target_entities: list[str] = Field(default_factory=list)
    transaction_reference: str | None = None
    status_filter: Literal['all', 'failed', 'succeeded', 'pending', 'open', 'resolved'] | None = None
    category: str | None = None
    availability: Literal['in_stock', 'limited', 'preorder'] | None = None
    max_price_inr: int | None = Field(default=None, ge=0)
    min_amount_inr: int | None = Field(default=None, ge=0)
    search_query: str | None = None
    sort_by: Literal['price_asc', 'price_desc', 'name'] | None = None
    product_names: list[str] = Field(default_factory=list)
    time_range_days: int | None = None
    use_previous_calendar_month: bool = False
    use_current_calendar_month: bool = False
    report_month: int | None = Field(default=None, ge=1, le=12)
    report_year: int | None = Field(default=None, ge=1, le=9998)
    export_csv: bool = False
    write_intent: bool = False
    required_outputs: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_question: str | None = None


class StructuredIntent(BaseModel):
    raw_text: str
    objective: Literal[
        'investigate_payment',
        'filter_payments',
        'triage_failed_payments',
        'open_linked_ticket',
        'list_tickets',
        'resolve_ticket',
        'monthly_report',
        'compare_products',
        'query_activity',
        'unsupported',
    ]
    target_service: Literal['transactions', 'products', 'tickets', 'reports', 'history', 'unknown'] = 'unknown'
    target_entities: list[str] = Field(default_factory=list)
    transaction_id: str | None = None
    transaction_reference: str | None = None
    product_ids: list[str] = Field(default_factory=list)
    filters: dict[str, Any] = Field(default_factory=dict)
    time_range_days: int | None = None
    write_intent: bool = False
    required_outputs: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_type: Literal['transaction', 'select_products', 'general'] | None = None
    clarification_question: str | None = None
    unsupported_reason: str | None = None
    planned_placeholder: bool = False
    parser_source: Literal['deterministic_fast_path', 'gemini', 'deterministic_fallback'] = 'deterministic_fallback'
    model_id: str | None = None


_UUID_PATTERN = re.compile(r'\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b', re.IGNORECASE)
_REF_PATTERN = re.compile(r'\b([A-Z]{2,8}-[A-Z0-9]{2,12}-\d+)\b', re.IGNORECASE)
_DAYS_PATTERN = re.compile(r'\b(\d{1,3}|seven)\s*days?\b', re.IGNORECASE)
_PRICE_PATTERN = re.compile(r'(?:under|below|less than|<=?)\s*(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?(?:/-)?', re.IGNORECASE)
_MIN_AMOUNT_PATTERN = re.compile(r'(?:above|over|greater than|more than|>=?)\s*(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?(?:/-)?', re.IGNORECASE)
_MONTH_YEAR_PATTERN = re.compile(
    r'\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+(20\d{2})\b',
    re.IGNORECASE,
)
_UNAMBIGUOUS_MONTH_TOKENS = (
    'january|jan|february|feb|march|mar|april|apr|june|jun|july|jul|'
    'august|aug|september|sept|sep|october|oct|november|nov|december|dec'
)
_MONTH_ONLY_PATTERN = re.compile(
    rf"\b({_UNAMBIGUOUS_MONTH_TOKENS})(?:['’]s)?\b(?:\s+(20\d{{2}}))?",
    re.IGNORECASE,
)
_YEAR_BEFORE_MONTH_PATTERN = re.compile(
    rf"\b(20\d{{2}})\s+({_UNAMBIGUOUS_MONTH_TOKENS}|may)\b",
    re.IGNORECASE,
)
_MAY_CONTEXT_PATTERN = re.compile(
    r"(?:\bMay(?:['’]s)?\b|\bmay\s+(20\d{2})\b|\bmay['’]s\b|\b(?:for|of|in|from)\s+may\b|\bmay\s+reports?\b)"
)
_MERCHANT_PATTERN = re.compile(
    r'\b(?:from|merchant)\s+([a-z0-9][a-z0-9\s&\.\-]{1,40}?)(?:\s+(?:above|over|below|under|greater|more|in\s+the\s+last|from\s+the\s+last|last|previous|past)|$)',
    re.IGNORECASE,
)
_WORK_BY_PATTERN = re.compile(
    r'\b(?:work\s+done\s+by|activity\s+(?:(?:performed|executed|done|completed)\s+)?(?:by|for)|workflows?\s+(?:(?:performed|executed|run|created)\s+)?(?:by|for))\s+([a-z][a-z0-9\s\.\-@]{1,40}?)(?=\s+(?:today|yesterday|this\s+week|in\s+the\s+last|last\s+\d+\s+days?)\b|[.!?]|$)',
    re.IGNORECASE,
)
_GENAI_CLIENTS: dict[str, genai.Client] = {}


def _parse_days_match(raw: str) -> int:
    return 7 if raw.lower() == 'seven' else int(raw)


def _parse_inr_match(match: re.Match[str] | None) -> int | None:
    if not match:
        return None
    val = float(match.group(1).replace(',', ''))
    if match.group(2) and match.group(2).lower() == 'k':
        val *= 1000.0
    return int(round(val * 100))


def _get_genai_client(api_key: str) -> genai.Client:
    client = _GENAI_CLIENTS.get(api_key)
    if client is None:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=15000))
        _GENAI_CLIENTS[api_key] = client
    return client


@lru_cache(maxsize=128)
def _cached_gemini_call(
    normalized_text: str,
    current_view: str,
    has_tx_ctx: bool,
    selected_products_count: int,
    model: str,
    api_key: str,
) -> str | None:
    prompt = (
        'You are an intent classifier for IntentOS (4 services: transactions, products, tickets, reports).\n'
        'Extract ONLY structured intent fields matching the JSON schema.\n'
        'Objectives:\n'
        '- investigate_payment (transactions): inspect why a specific payment failed\n'
        '- filter_payments (transactions): list/show payments by status or date range\n'
        '- open_linked_ticket (tickets): inspect/open existing support ticket linked to a payment (read-only)\n'
        '- triage_failed_payments (tickets): create support tickets for failed payments without tickets\n'
        '- list_tickets (tickets): show open/unresolved or all support tickets\n'
        '- monthly_report (reports): prepare or export a report (use_previous_calendar_month=true for "last month", use_current_calendar_month=true for "this month", or set report_month 1-12 and optional report_year when a specific month name like October is requested)\n'
        '- compare_products (products): compare 3 products, optionally filtered by category/max_price_inr/sort_by\n'
        '- unsupported: anything outside these 4 services\n'
        'A request to tell, show, list, or display unsuccessful charges is filter_payments with status_filter=failed and write_intent=false. '
        'Select a ticket write only if the user expressly asks to create or resolve a support ticket.\n'
        'Never generate SQL, JS, or action sequences.\n'
        f'UI View: {current_view}; Selected Payment Context: {has_tx_ctx}; Selected Products: {selected_products_count}.\n'
        f'User Goal: {normalized_text}'
    )
    try:
        client = _get_genai_client(api_key)
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type='application/json',
                response_schema=GeminiIntentExtraction,
            ),
        )
        if not response.text:
            logger.warning('Gemini interpretation returned an empty response')
        return response.text or None
    except Exception as error:
        status = getattr(error, 'code', None)
        message = str(getattr(error, 'message', '')).lower()
        category = next(
            (label for phrase, label in (
                ('location is not supported', 'provider_location_rejected'),
                ('free tier is not available', 'provider_free_tier_unavailable'),
                ('api key not valid', 'provider_key_rejected'),
                ('api key expired', 'provider_key_expired'),
                ('response_schema', 'provider_schema_rejected'),
            ) if phrase in message),
            'unclassified',
        )
        logger.warning(
            'Gemini interpretation failed: error_type=%s http_status=%s category=%s',
            type(error).__name__,
            status if isinstance(status, int) else 'unavailable',
            category,
        )
        return None


def _try_gemini_extract(text: str, context: IntentContextInput) -> tuple[GeminiIntentExtraction | None, str | None]:
    api_key = (os.getenv('GEMINI_API_KEY') or '').strip()
    if not api_key:
        return None, None
    model = (os.getenv('GEMINI_MODEL') or 'gemini-2.5-flash').strip()
    raw_text = _cached_gemini_call(
        text.strip(),
        context.current_view,
        bool(context.transaction_id),
        len(context.product_ids),
        model,
        api_key,
    )
    if not raw_text:
        return None, model
    try:
        return GeminiIntentExtraction.model_validate(json.loads(raw_text)), model
    except (ValueError, TypeError):
        logger.warning('Gemini interpretation failed schema validation')
        return None, model


def _fast_path_parse(text: str, context: IntentContextInput) -> dict[str, Any] | None:
    """Deterministic fast path for unambiguous requests (<1ms)."""
    lower = text.strip().lower().rstrip('.!?')
    ref_match = _REF_PATTERN.search(text)
    days_match = _DAYS_PATTERN.search(text)
    price_match = _PRICE_PATTERN.search(text)
    min_amt_match = _MIN_AMOUNT_PATTERN.search(text)

    if re.search(r'\b(pdf|usd|eur|gbp|refund|delete)\b', lower):
        return {
            'objective': 'unsupported',
            'target_service': 'unknown',
            'target_entities': [],
            'write_intent': False,
            'required_outputs': [],
            'unsupported_reason': 'This workspace supports INR operations, CSV exports, and ticket creation/resolution; PDF/foreign-currency/refund/delete constraints are unsupported.',
        }

    if 'compare' in lower and any(w in lower for w in ('phone', 'smartphone', 'tablet', 'monitor', 'server')):
        return {
            'objective': 'unsupported',
            'target_service': 'products',
            'target_entities': ['products'],
            'write_intent': False,
            'required_outputs': [],
            'unsupported_reason': 'That product category is not available in the catalogue. Supported categories: Laptop, Payment Gateway, Treasury & Payouts, POS & Hardware.',
        }

    if (
        ('workflow' in lower or 'workflows' in lower or 'activity' in lower or 'audit' in lower or 'work done by' in lower)
        and not ref_match
        and 'compare' not in lower
        and 'report' not in lower
    ):
        act_status = (
            'completed'
            if ('completed' in lower or 'verified' in lower)
            else (
                'failed'
                if 'failed' in lower
                else (
                    'cancelled'
                    if 'cancelled' in lower or 'canceled' in lower
                    else (
                        'blocked'
                        if 'blocked' in lower
                        else ('planned' if ('awaiting' in lower or 'pending' in lower) else 'all')
                    )
                )
            )
        )
        act_source = 'manual' if 'manual' in lower else ('intent' if 'intent' in lower else 'all')
        act_filters: dict[str, Any] = {'status': act_status, 'source': act_source}
        if 'today' in lower:
            today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            tomorrow_start = today_start + timedelta(days=1)
            act_filters.update({'date_from': today_start.isoformat(), 'date_to': tomorrow_start.isoformat(), 'period_label': 'Today'})
        elif 'yesterday' in lower:
            today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            yest_start = today_start - timedelta(days=1)
            act_filters.update({'date_from': yest_start.isoformat(), 'date_to': today_start.isoformat(), 'period_label': 'Yesterday'})
        elif 'this week' in lower or 'last week' in lower:
            end_dt = datetime.now(timezone.utc) + timedelta(days=1)
            start_dt = end_dt - timedelta(days=8)
            act_filters.update({'date_from': start_dt.isoformat(), 'date_to': end_dt.isoformat(), 'period_label': 'This week'})
        elif days_match:
            days = _parse_days_match(days_match.group(1))
            end_dt = datetime.now(timezone.utc) + timedelta(days=1)
            start_dt = end_dt - timedelta(days=days + 1)
            act_filters.update({'date_from': start_dt.isoformat(), 'date_to': end_dt.isoformat(), 'period_label': f'Last {days} days'})

        by_match = _WORK_BY_PATTERN.search(text)
        if by_match:
            act_filters['actor_query'] = by_match.group(1).strip().rstrip('.!?')
            act_filters['scope'] = 'workspace'
        elif 'workspace' in lower or 'team' in lower or 'all users' in lower:
            act_filters['scope'] = 'workspace'
        else:
            act_filters['scope'] = 'self'

        return {
            'objective': 'query_activity',
            'target_service': 'history',
            'target_entities': ['runs'],
            'filters': act_filters,
            'write_intent': False,
            'required_outputs': ['activity_runs'],
        }

    if 'laptop' in lower and 'compare' in lower:
        max_price_minor = _parse_inr_match(price_match)
        avail = 'in_stock' if ('available' in lower or 'in stock' in lower) else None
        req_count = 2 if ('two' in lower or re.search(r'\b2\b', lower)) else (3 if ('three' in lower or re.search(r'\b3\b', lower)) else None)
        return {
            'objective': 'compare_products',
            'target_service': 'products',
            'target_entities': ['products'],
            'filters': {
                'category': 'Laptop',
                **({'availability': avail} if avail else {}),
                **({'max_price_minor': max_price_minor} if max_price_minor else {}),
                **({'expected_count': req_count} if req_count else {}),
                'sort_by': 'price_asc',
            },
            'write_intent': False,
            'required_outputs': ['product_comparison'],
        }

    if (
        lower in (
            'compare these three products',
            'compare these two products',
            'compare 3 products',
            'compare 2 products',
            'compare products',
            'compare these products by price',
            'show my selected products side by side',
        )
        or ('compare' in lower and 'product' in lower and not any(w in lower for w in ('phone', 'smartphone', 'tablet', 'monitor', 'server')))
    ):
        max_price_minor = _parse_inr_match(price_match)
        avail = 'in_stock' if ('available' in lower or 'in stock' in lower) else None
        req_count = 2 if ('two' in lower or re.search(r'\b2\b', lower)) else (3 if ('three' in lower or re.search(r'\b3\b', lower)) else None)
        return {
            'objective': 'compare_products',
            'target_service': 'products',
            'target_entities': ['products'],
            'filters': {
                **({'availability': avail} if avail else {}),
                **({'max_price_minor': max_price_minor} if max_price_minor else {}),
                **({'expected_count': req_count} if req_count else {}),
                **({'sort_by': 'price_asc'} if ('by price' in lower or max_price_minor) else {}),
            },
            'write_intent': False,
            'required_outputs': ['product_comparison'],
        }

    month_year = _extract_month_year_from_text(text)
    if month_year and (
        'report' in lower
        or 'monthly' in lower
        or 'summary' in lower
        or ('export' in lower and 'payment' not in lower and 'transaction' not in lower)
    ):
        month_num, year_num = month_year
        return {
            'objective': 'monthly_report',
            'target_service': 'reports',
            'target_entities': ['transactions', 'reports'],
            'filters': {
                'period': 'custom_month',
                'month': month_num,
                'year': year_num,
                'export_csv': 'export' in lower,
            },
            'write_intent': False,
            'required_outputs': ['summary_metrics', 'status_breakdown', 'failure_codes', 'csv_export'],
        }

    if lower in (
        "prepare a report using last month's data",
        'prepare a report using last month data',
        'prepare monthly report',
        'prepare a monthly report',
        'generate monthly report',
        'generate a monthly report',
        'prepare a report for this month',
        'prepare a report for current month',
        'export this report',
    ) or (
        ('report' in lower or 'monthly' in lower)
        and any(p in lower for p in ('this month', 'current month', 'last month', 'previous month'))
        and 'payment' not in lower
        and 'transaction' not in lower
        and 'ticket' not in lower
    ):
        period = 'current_calendar_month' if ('this month' in lower or 'current month' in lower) else 'previous_calendar_month'
        return {
            'objective': 'monthly_report',
            'target_service': 'reports',
            'target_entities': ['transactions', 'reports'],
            'filters': {'period': period, 'export_csv': 'export' in lower},
            'write_intent': False,
            'required_outputs': ['summary_metrics', 'status_breakdown', 'failure_codes', 'csv_export'],
        }

    if 'just created' in lower and 'ticket' in lower:
        return {
            'objective': 'list_tickets',
            'target_service': 'tickets',
            'target_entities': ['tickets'],
            'filters': {
                'status': 'all',
                'ticket_ids': list(context.last_created_ticket_ids),
                'just_created': True,
            },
            'write_intent': False,
            'required_outputs': ['tickets_list'],
        }

    if re.search(r'\bresolve\b', lower) and 'ticket' in lower:
        return {
            'objective': 'resolve_ticket',
            'target_service': 'tickets',
            'target_entities': ['tickets'],
            'filters': {'ticket_id': context.selected_ticket_id},
            'write_intent': True,
            'required_outputs': ['resolved_ticket'],
        }

    if lower in (
        'show unresolved support tickets',
        'show open support tickets',
        'show support tickets',
        'list open support tickets',
        'show unresolved tickets',
        'show open tickets',
        'list support tickets',
        'show resolved support tickets',
    ) or (
        'ticket' in lower and ('gateway timeout' in lower or 'insufficient funds' in lower or 'expired card' in lower)
    ) or (
        re.search(r'\b(?:show|list|view|find)\b.*\b(?:unresolved|open|resolved|all)\s+(?:support\s+)?tickets?\b', lower)
        and not ref_match
        and 'this payment' not in lower
        and 'this transaction' not in lower
    ):
        search_term = (
            'gateway_timeout'
            if 'gateway timeout' in lower
            else ('insufficient_funds' if 'insufficient funds' in lower else ('expired_card' if 'expired card' in lower else None))
        )
        tk_status = (
            'resolved'
            if 'resolved' in lower and 'unresolved' not in lower
            else ('open' if ('unresolved' in lower or 'open' in lower) else 'all')
        )
        return {
            'objective': 'list_tickets',
            'target_service': 'tickets',
            'target_entities': ['tickets'],
            'filters': {
                'status': tk_status,
                **({'search': search_term} if search_term else {}),
            },
            'write_intent': False,
            'required_outputs': ['tickets_list'],
        }

    if (
        ('payment' in lower or 'transaction' in lower)
        and ('this ticket' in lower or 'selected ticket' in lower)
        and ('associated' in lower or 'linked' in lower or 'for ' in lower or 'from ' in lower)
    ):
        return {
            'objective': 'investigate_payment',
            'target_service': 'transactions',
            'target_entities': ['transaction', 'ticket'],
            'from_ticket_id': context.selected_ticket_id,
            'filters': {},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
        }

    is_explicit_create_ticket = (
        ('ticket' in lower or 'support case' in lower)
        and (
            any(v in lower for v in ('create', 'make', 'file', 'prepare', 'raise'))
            or bool(re.search(r'\bopen\s+(?:a|new|support)\s+tickets?\b', lower))
        )
    )
    is_linked_ticket_lookup = (
        ('ticket' in lower or 'support case' in lower)
        and not is_explicit_create_ticket
        and 'does this payment have' not in lower
        and 'have a support ticket' not in lower
        and (
            'linked' in lower
            or 'related' in lower
            or 'associated' in lower
            or (
                bool(ref_match)
                and any(w in lower for w in ('show', 'open', 'view', 'take me', 'find'))
            )
            or (
                ('this payment' in lower or 'this transaction' in lower)
                and any(w in lower for w in ('show', 'open', 'view', 'take me'))
            )
        )
    )
    if is_linked_ticket_lookup:
        return {
            'objective': 'open_linked_ticket',
            'target_service': 'tickets',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': None if ref_match else context.transaction_id,
            'transaction_reference': ref_match.group(1).upper() if ref_match else context.transaction_reference,
            'filters': {'lookup_only': True},
            'write_intent': False,
            'required_outputs': ['related_ticket'],
        }

    if (
        ('does this payment have' in lower or 'have a support ticket' in lower)
        and ('this payment' in lower or 'this transaction' in lower or bool(ref_match))
    ):
        return {
            'objective': 'investigate_payment',
            'target_service': 'transactions',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': None if ref_match else context.transaction_id,
            'transaction_reference': ref_match.group(1).upper() if ref_match else context.transaction_reference,
            'filters': {},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
        }

    has_ticket_verb = is_explicit_create_ticket
    if ref_match and has_ticket_verb and ('ticket' in lower or 'support case' in lower):
        ref_code = ref_match.group(1).upper()
        return {
            'objective': 'triage_failed_payments',
            'target_service': 'tickets',
            'target_entities': ['transactions', 'tickets'],
            'transaction_reference': ref_code,
            'filters': {
                'status': 'failed',
                'unresolved_only': True,
                'transaction_reference': ref_code,
            },
            'time_range_days': 365,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
        }

    if has_ticket_verb and 'ticket' in lower and ('this payment' in lower or 'this transaction' in lower):
        return {
            'objective': 'triage_failed_payments',
            'target_service': 'tickets',
            'target_entities': ['transactions', 'tickets'],
            'transaction_id': context.transaction_id,
            'transaction_reference': context.transaction_reference,
            'filters': {'status': 'failed', 'unresolved_only': True, 'single_target': True},
            'time_range_days': 365,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
        }

    if has_ticket_verb and 'ticket' in lower and ('these payment' in lower or 'those transaction' in lower or 'those payment' in lower):
        inherited = dict(context.active_filters or {})
        days = _parse_days_match(days_match.group(1)) if days_match else (inherited.get('time_range_days') or 7)
        parsed_min = _parse_inr_match(min_amt_match)
        min_minor = parsed_min if parsed_min is not None else inherited.get('min_amount_minor')
        return {
            'objective': 'triage_failed_payments',
            'target_service': 'tickets',
            'target_entities': ['transactions', 'tickets'],
            'filters': {
                'status': 'failed',
                'unresolved_only': True,
                **({'min_amount_minor': min_minor} if min_minor is not None else {}),
            },
            'time_range_days': days,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
        }

    if has_ticket_verb and ('ticket' in lower or 'support case' in lower) and ('failed' in lower or 'without' in lower or 'eligible' in lower):
        days = _parse_days_match(days_match.group(1)) if days_match else 7
        min_minor = _parse_inr_match(min_amt_match)
        return {
            'objective': 'triage_failed_payments',
            'target_service': 'tickets',
            'target_entities': ['transactions', 'tickets'],
            'filters': {
                'status': 'failed',
                'unresolved_only': True,
                **({'min_amount_minor': min_minor} if min_minor is not None else {}),
            },
            'time_range_days': days,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
        }

    if (
        ('only ' in lower or 'those ' in lower or 'these ' in lower)
        and 'ticket' not in lower
        and 'product' not in lower
        and (min_amt_match or 'failed' in lower or 'succeeded' in lower or 'successful' in lower)
    ):
        inherited = dict(context.active_filters or {})
        status = (
            'failed'
            if 'failed' in lower
            else ('succeeded' if ('succeeded' in lower or 'successful' in lower) else inherited.get('status', 'all'))
        )
        parsed_min = _parse_inr_match(min_amt_match)
        min_minor = parsed_min if parsed_min is not None else inherited.get('min_amount_minor')
        days = (
            _parse_days_match(days_match.group(1))
            if days_match
            else inherited.get('time_range_days')
        )
        return {
            'objective': 'filter_payments',
            'target_service': 'transactions',
            'target_entities': ['transactions'],
            'filters': {
                'status': status,
                **({'min_amount_minor': min_minor} if min_minor is not None else {}),
                **({'search': inherited['search']} if inherited.get('search') else {}),
            },
            'time_range_days': days,
            'write_intent': False,
            'required_outputs': ['filtered_transactions'],
        }

    failure_code_search = (
        'gateway_timeout'
        if 'gateway timeout' in lower
        else (
            'insufficient_funds'
            if 'insufficient funds' in lower
            else (
                'expired_card'
                if 'expired card' in lower
                else (
                    'suspected_fraud'
                    if 'suspected fraud' in lower
                    else ('duplicate_attempt' if 'duplicate attempt' in lower else None)
                )
            )
        )
    )
    if (
        ('show' in lower or 'list' in lower or 'find' in lower)
        and ('payment' in lower or 'transaction' in lower)
        and 'ticket' not in lower
        and 'why' not in lower
        and 'this payment' not in lower
        and 'this transaction' not in lower
        and not ref_match
    ):
        statuses = {
            status for status, pattern in (
                ('failed', r'\b(?:failed|faild|failure|failures)\b'),
                ('succeeded', r'\b(?:succeeded|successful)\b'),
                ('pending', r'\bpending\b'),
            ) if re.search(pattern, lower)
        }
        if failure_code_search:
            statuses.add('failed')
        if len(statuses) > 1:
            return {
                'objective': 'filter_payments',
                'target_service': 'transactions',
                'clarification_needed': True,
                'clarification_type': 'general',
                'clarification_question': 'Which payment status should I filter by: failed, successful, or pending?',
            }
        status = next(iter(statuses), 'all')
        days = 7 if 'last week' in lower else (_parse_days_match(days_match.group(1)) if days_match else None)
        extra_filters: dict[str, Any] = {'status': status}
        min_minor = _parse_inr_match(min_amt_match)
        if min_minor is not None:
            extra_filters['min_amount_minor'] = min_minor
        if failure_code_search:
            extra_filters['search'] = failure_code_search
        else:
            merchant_match = _MERCHANT_PATTERN.search(lower)
            if (
                merchant_match
                and not merchant_match.group(1).strip().startswith(
                    ('the last ', 'the previous ', 'the past ', 'last ', 'previous ', 'this ', 'past ', 'yesterday', 'today', '20')
                )
            ):
                cand_m = merchant_match.group(1).strip()
                if not re.match(r'^(\d+\s*days?|the\s+\d+)', cand_m):
                    extra_filters['search'] = cand_m
        if 'yesterday' in lower:
            today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            yest_start = today_start - timedelta(days=1)
            extra_filters.update({'date_from': yest_start.isoformat(), 'date_to': today_start.isoformat(), 'period_label': 'Yesterday'})
        elif 'last month' in lower:
            s_iso, e_iso, label = previous_calendar_month_bounds()
            extra_filters.update({'date_from': s_iso, 'date_to': e_iso, 'period_label': label})
        return {
            'objective': 'filter_payments',
            'target_service': 'transactions',
            'target_entities': ['transactions'],
            'filters': extra_filters,
            'time_range_days': days,
            'write_intent': False,
            'required_outputs': ['filtered_transactions'],
        }

    if ref_match and (
        any(w in lower for w in ('why', 'fail', 'investigate', 'inspect', 'what happened', 'wrong', 'find', 'show', 'open', 'check'))
        or lower == ref_match.group(1).lower()
    ):
        return {
            'objective': 'investigate_payment',
            'target_service': 'transactions',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': None,
            'transaction_reference': ref_match.group(1).upper(),
            'filters': {'status': 'failed'} if ('why' in lower or 'fail' in lower or 'wrong' in lower) else {},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
        }

    if lower in (
        'find why this payment failed',
        'find why this successful payment failed',
        'why did this payment fail',
        'why did this payment failed',
        'why did this fail',
        'why did it fail',
        'what happened to this payment',
    ):
        return {
            'objective': 'investigate_payment',
            'target_service': 'transactions',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': context.transaction_id,
            'transaction_reference': context.transaction_reference,
            'filters': {'status': 'failed'},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
        }

    return None


def _deterministic_fallback_parse(text: str, context: IntentContextInput) -> dict[str, Any]:
    lower = text.strip().lower()
    ref_match = _REF_PATTERN.search(text)
    days_match = _DAYS_PATTERN.search(text)
    price_match = _PRICE_PATTERN.search(text)

    if 'compare' in lower or 'product' in lower or 'laptop' in lower:
        max_price_minor = int(price_match.group(1).replace(',', '')) * 100 if price_match else None
        return {
            'objective': 'compare_products',
            'target_service': 'products',
            'target_entities': ['products'],
            'filters': {
                **({'category': 'Laptop'} if 'laptop' in lower else {}),
                **({'max_price_minor': max_price_minor} if max_price_minor else {}),
                **({'sort_by': 'price_asc'} if 'price' in lower or max_price_minor else {}),
            },
            'write_intent': False,
            'required_outputs': ['product_comparison'],
        }

    if 'report' in lower or 'last month' in lower or 'monthly' in lower or 'export' in lower:
        fb_month_year = _extract_month_year_from_text(text)
        if fb_month_year:
            fb_filters: dict[str, Any] = {
                'period': 'custom_month',
                'month': fb_month_year[0],
                'year': fb_month_year[1],
                'export_csv': 'export' in lower,
            }
        elif 'this month' in lower or 'current month' in lower:
            fb_filters = {'period': 'current_calendar_month', 'export_csv': 'export' in lower}
        else:
            fb_filters = {'period': 'previous_calendar_month', 'export_csv': 'export' in lower}
        return {
            'objective': 'monthly_report',
            'target_service': 'reports',
            'target_entities': ['transactions', 'reports'],
            'filters': fb_filters,
            'write_intent': False,
            'required_outputs': ['summary_metrics', 'status_breakdown', 'failure_codes', 'csv_export'],
        }

    if 'ticket' in lower or 'support' in lower:
        return {
            'objective': 'list_tickets',
            'target_service': 'tickets',
            'target_entities': ['tickets'],
            'filters': {'status': 'open' if ('unresolved' in lower or 'open' in lower) else 'all'},
            'write_intent': False,
            'required_outputs': ['tickets_list'],
        }

    if ('show' in lower or 'list' in lower) and ('payment' in lower or 'transaction' in lower):
        status = 'failed' if 'failed' in lower else ('succeeded' if 'succeeded' in lower else 'all')
        days = 7 if 'last week' in lower else (_parse_days_match(days_match.group(1)) if days_match else None)
        return {
            'objective': 'filter_payments',
            'target_service': 'transactions',
            'target_entities': ['transactions'],
            'filters': {'status': status},
            'time_range_days': days,
            'write_intent': False,
            'required_outputs': ['filtered_transactions'],
        }

    if any(kw in lower for kw in ('why', 'fail', 'investigate', 'reason', 'payment', 'transaction', 'happened')):
        tx_ref = ref_match.group(1).upper() if ref_match else context.transaction_reference
        return {
            'objective': 'investigate_payment',
            'target_service': 'transactions',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': context.transaction_id,
            'transaction_reference': tx_ref,
            'filters': {'status': 'failed'},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
        }

    return {
        'objective': 'unsupported',
        'target_service': 'unknown',
        'target_entities': [],
        'write_intent': False,
        'required_outputs': [],
        'unsupported_reason': (
            'Unsupported intent. Try investigating a failed payment, filtering payments, comparing 3 products, '
            'preparing last month’s report, or creating support tickets for unresolved failed payments.'
        ),
    }


def interpret_intent(
    text: str,
    context: IntentContextInput,
    repo: Any,
    workspace_id: str,
    actor_user_id: str | None = None,
    actor_role: str | None = None,
) -> StructuredIntent:
    """Interpret user objective via fast path or Gemini, then validate entities against DB."""
    cleaned = text.strip()
    if not cleaned:
        return StructuredIntent(
            raw_text=text,
            objective='unsupported',
            clarification_needed=True,
            clarification_type='general',
            clarification_question='Please enter a goal across Payments, Products, Support, or Reports.',
        )
    if len(cleaned) > 1000:
        return StructuredIntent(
            raw_text=cleaned[:1000],
            objective='unsupported',
            clarification_needed=True,
            clarification_type='general',
            clarification_question='Intent text is too long (maximum 1000 characters). Please shorten your request.',
        )

    context = _parsing_context(context)
    clauses = re.split(r';\s*|\band\s+(?:then\s+)?(?=(?:show|list|find|create|resolve|open|export|prepare|generate|compare)\b)', cleaned, flags=re.IGNORECASE)
    if len(clauses) > 1:
        separate = {_clause['objective'] for clause in clauses if (_clause := _fast_path_parse(clause, context))}
        if len(separate - {'unsupported'}) > 1 and separate & {'monthly_report', 'compare_products'}:
            return StructuredIntent(
                raw_text=cleaned, objective='unsupported', clarification_needed=True,
                clarification_type='general', clarification_question='Which objective should I handle first? Submit one objective at a time.',
            )
    fast = _fast_path_parse(cleaned, context)
    model_id: str | None = None
    parser_source: Literal['deterministic_fast_path', 'gemini', 'deterministic_fallback']

    if fast is not None:
        candidate = fast
        parser_source = 'deterministic_fast_path'
    else:
        gemini_parsed, model_id = _try_gemini_extract(cleaned, context)
        if gemini_parsed is not None:
            parser_source = 'gemini'
            if gemini_parsed.write_intent or gemini_parsed.objective in ('triage_failed_payments', 'resolve_ticket'):
                return StructuredIntent(
                    raw_text=cleaned, objective='unsupported', parser_source=parser_source, model_id=model_id,
                    clarification_needed=True, clarification_type='general',
                    clarification_question='Would you like to look up a record or change a support ticket? State the operation explicitly.',
                )
            filters: dict[str, Any] = {}
            if gemini_parsed.status_filter:
                filters['status'] = gemini_parsed.status_filter
            if gemini_parsed.category:
                filters['category'] = gemini_parsed.category
            if gemini_parsed.availability:
                filters['availability'] = gemini_parsed.availability
            if gemini_parsed.max_price_inr is not None:
                filters['max_price_minor'] = gemini_parsed.max_price_inr * 100
            if gemini_parsed.min_amount_inr is not None:
                filters['min_amount_minor'] = gemini_parsed.min_amount_inr * 100
            if gemini_parsed.search_query:
                filters['search'] = gemini_parsed.search_query
            if gemini_parsed.sort_by:
                filters['sort_by'] = gemini_parsed.sort_by
            if gemini_parsed.report_month and 1 <= gemini_parsed.report_month <= 12:
                filters['period'] = 'custom_month'
                filters['month'] = gemini_parsed.report_month
                filters['year'] = _resolve_month_year(gemini_parsed.report_month, gemini_parsed.report_year)
            elif gemini_parsed.use_current_calendar_month:
                filters['period'] = 'current_calendar_month'
            elif gemini_parsed.use_previous_calendar_month:
                filters['period'] = 'previous_calendar_month'
            if gemini_parsed.export_csv:
                filters['export_csv'] = True
            candidate = {
                'objective': gemini_parsed.objective,
                'target_service': gemini_parsed.target_service,
                'target_entities': gemini_parsed.target_entities,
                'transaction_id': context.transaction_id if gemini_parsed.objective == 'investigate_payment' else None,
                'transaction_reference': gemini_parsed.transaction_reference or (context.transaction_reference if gemini_parsed.objective == 'investigate_payment' else None),
                'product_names': gemini_parsed.product_names,
                'filters': filters,
                'time_range_days': gemini_parsed.time_range_days,
                'write_intent': gemini_parsed.write_intent,
                'required_outputs': gemini_parsed.required_outputs,
                'clarification_needed': gemini_parsed.clarification_needed,
                'clarification_question': gemini_parsed.clarification_question,
                'unsupported_reason': (
                    'Unsupported intent for the IntentOS services.'
                    if gemini_parsed.objective == 'unsupported'
                    else None
                ),
            }
        else:
            parser_source = 'deterministic_fallback'
            candidate = _deterministic_fallback_parse(cleaned, context)

    # --- Entity & date normalization (scoped strictly to target service) ---
    obj = candidate['objective']

    explicit_refs = {value.upper() for value in _REF_PATTERN.findall(cleaned)}
    explicit_ids = {value.lower() for value in _UUID_PATTERN.findall(cleaned)}
    if obj in ('investigate_payment', 'open_linked_ticket', 'triage_failed_payments', 'resolve_ticket') and len(explicit_refs) + len(explicit_ids) > 1:
        return StructuredIntent(
            raw_text=cleaned, objective=obj, target_service=candidate['target_service'],
            parser_source=parser_source, clarification_needed=True, clarification_type='general',
            clarification_question='Which single record should I use? Provide one payment reference or ticket ID.',
        )
    explicit_ref = next(iter(explicit_refs), None)
    explicit_id = next(iter(explicit_ids), None)

    if obj in ('investigate_payment', 'open_linked_ticket'):
        from_ticket = candidate.pop('from_ticket_id', None)
        tx_row = None
        if explicit_ref:
            tx_row = repo.get_transaction_by_reference(workspace_id, explicit_ref)
        elif explicit_id:
            if re.search(r'ticket\s+(?:id\s+)?#?' + re.escape(explicit_id), cleaned, re.IGNORECASE):
                ticket = repo.get_ticket(workspace_id, explicit_id)
                tx_row = repo.get_transaction(workspace_id, ticket['transaction_id']) if ticket else None
            else:
                tx_row = repo.get_transaction(workspace_id, explicit_id)
        elif from_ticket or 'this ticket' in cleaned.lower() or 'selected ticket' in cleaned.lower():
            ticket_id = from_ticket or context.selected_ticket_id
            ticket = repo.get_ticket(workspace_id, ticket_id) if ticket_id else None
            tx_row = repo.get_transaction(workspace_id, ticket['transaction_id']) if ticket else None
        elif context.transaction_id:
            tx_row = repo.get_transaction(workspace_id, context.transaction_id)
        elif context.transaction_reference:
            tx_row = repo.get_transaction_by_reference(workspace_id, context.transaction_reference)

        candidate.update(
            transaction_id=tx_row['id'] if tx_row else None,
            transaction_reference=tx_row['reference'] if tx_row else None,
            clarification_needed=tx_row is None,
            clarification_type=None if tx_row else 'transaction',
            clarification_question=None if tx_row else (
                'Select an available payment or enter its reference (e.g. PAY-SYN-1001). '
                'The referenced payment could not be identified in your authorized workspace.'
            ),
        )
    elif obj == 'triage_failed_payments':
        filters = dict(candidate.get('filters') or {})
        if explicit_ref or explicit_id or filters.get('single_target'):
            if explicit_ref:
                transaction = repo.get_transaction_by_reference(workspace_id, explicit_ref)
            elif explicit_id or context.transaction_id:
                transaction = repo.get_transaction(workspace_id, explicit_id or context.transaction_id)
            else:
                transaction = repo.get_transaction_by_reference(workspace_id, context.transaction_reference) if context.transaction_reference else None
            if transaction:
                candidate['transaction_id'] = transaction['id']
                candidate['transaction_reference'] = transaction['reference']
                filters.update(single_target=True, transaction_reference=transaction['reference'])
            else:
                candidate['clarification_needed'] = True
                candidate['clarification_type'] = 'transaction'
                candidate['clarification_question'] = 'Which payment should I create a ticket for? Select an available payment or provide a valid reference.'
            candidate['filters'] = filters
    elif obj == 'resolve_ticket':
        if explicit_ref:
            transaction = repo.get_transaction_by_reference(workspace_id, explicit_ref)
            ticket = repo.get_ticket_by_transaction(workspace_id, transaction['id']) if transaction else None
        else:
            ticket_id = explicit_id or context.selected_ticket_id
            ticket = repo.get_ticket(workspace_id, ticket_id) if ticket_id else None
        candidate.update(
            transaction_id=None,
            transaction_reference=None,
            filters={'ticket_id': ticket['id']} if ticket else {},
            clarification_needed=ticket is None,
            clarification_type=None if ticket else 'general',
            clarification_question=None if ticket else (
                'Which support ticket should I resolve? Select an available ticket or provide its ID or payment reference.'
            ),
        )
    else:
        # Never leak selected payment context into non-payment objectives
        candidate['transaction_id'] = None
        candidate['transaction_reference'] = None

    if obj == 'triage_failed_payments' and not candidate.get('time_range_days'):
        candidate['time_range_days'] = 7

    if obj == 'monthly_report':
        filters = dict(candidate.get('filters') or {})
        explicit_date = re.search(r'\b(20\d\d)-(\d{2})-(\d{2})\b', cleaned)
        named_date = re.search(rf'\b({"|".join(_MONTH_NAMES)})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b', cleaned, re.IGNORECASE)
        try:
            if explicit_date:
                datetime(*(int(value) for value in explicit_date.groups()))
            if named_date:
                month, day, year = named_date.groups()
                datetime(int(year), _MONTH_NAMES[month.lower()], int(day))
        except ValueError:
            return StructuredIntent(
                raw_text=cleaned, objective=obj, target_service='reports', parser_source=parser_source,
                clarification_needed=True, clarification_type='general',
                clarification_question='That date is invalid. Provide a valid calendar month and year.',
            )
        if 'export this report' in cleaned.lower() and not (context.report_date_from and context.report_date_to):
            candidate['clarification_needed'] = True
            candidate['clarification_type'] = 'general'
            candidate['clarification_question'] = 'Which report should I export? Open a report and enable context, or provide a month.'

        if filters.get('period') != 'custom_month':
            explicit_month_year = _extract_month_year_from_text(cleaned)
            if explicit_month_year:
                filters['period'] = 'custom_month'
                filters['month'] = explicit_month_year[0]
                filters['year'] = explicit_month_year[1]
        if filters.get('period') == 'custom_month' and filters.get('year') and filters.get('month'):
            start_iso, end_iso, label = specific_calendar_month_bounds(int(filters['year']), int(filters['month']))
            filters['date_from'] = start_iso
            filters['date_to'] = end_iso
            filters['period_label'] = label
        elif context.report_date_from and context.report_date_to and 'export' in cleaned.lower():
            filters['date_from'] = context.report_date_from
            filters['date_to'] = context.report_date_to
            filters['period_label'] = f'{context.report_date_from[:10]} to {context.report_date_to[:10]}'
        elif filters.get('period') == 'current_calendar_month':
            start_iso, end_iso, label = current_calendar_month_bounds()
            filters['date_from'] = start_iso
            filters['date_to'] = end_iso
            filters['period_label'] = label
        else:
            start_iso, end_iso, label = previous_calendar_month_bounds()
            filters['date_from'] = start_iso
            filters['date_to'] = end_iso
            filters['period_label'] = label
            filters['period'] = 'previous_calendar_month'
        candidate['filters'] = filters

    if obj == 'query_activity':
        candidate['transaction_id'] = None
        candidate['transaction_reference'] = None
        act_filters = dict(candidate.get('filters') or {})
        actor_query = (act_filters.get('actor_query') or '').strip()
        if actor_query:
            members = repo.list_workspace_members(workspace_id)
            q_low = actor_query.lower()
            matches = [
                m for m in members
                if q_low in (m.get('name') or '').lower() or q_low in (m.get('email') or '').lower()
            ]
            if len(matches) == 0:
                candidate['clarification_needed'] = True
                candidate['clarification_type'] = 'general'
                candidate['clarification_question'] = (
                    f'No workspace member matched "{actor_query}". Specify an authorized member name or view your own activity.'
                )
            elif len(matches) > 1:
                names = ', '.join(m['name'] for m in matches[:4])
                candidate['clarification_needed'] = True
                candidate['clarification_type'] = 'general'
                candidate['clarification_question'] = (
                    f'Multiple workspace members match "{actor_query}" ({names}). Please clarify which member.'
                )
            else:
                matched_member = matches[0]
                if actor_role and actor_role != 'admin' and actor_user_id and matched_member['user_id'] != actor_user_id:
                    act_filters['permission_denied_actor'] = matched_member['name']
                else:
                    act_filters['actor_id'] = matched_member['user_id']
                    act_filters['actor_label'] = matched_member['name']
        elif act_filters.get('scope') == 'workspace' and actor_role and actor_role != 'admin':
            act_filters['permission_denied_scope'] = True
        candidate['filters'] = act_filters

    if obj == 'compare_products':
        filters = dict(candidate.get('filters') or {})
        selected_ids = list(dict.fromkeys(context.product_ids))
        req_count = filters.get('expected_count')
        target_cap = req_count if req_count in (2, 3) else 3

        if filters.get('category') or filters.get('max_price_minor') or filters.get('availability'):
            matched = repo.list_products(
                workspace_id,
                category=filters.get('category'),
                max_price_minor=filters.get('max_price_minor'),
                availability=filters.get('availability'),
                sort_by=filters.get('sort_by') or 'price_asc',
                limit=10,
            )
            selected_ids = [p['id'] for p in matched[:target_cap]]
            min_required = req_count if req_count in (2, 3) else 2
            if len(selected_ids) < min_required:
                candidate['clarification_needed'] = True
                candidate['clarification_type'] = 'select_products'
                filters['available_count'] = len(matched)
                filters['requested_count'] = req_count or 3
                if len(matched) >= 2:
                    candidate['clarification_question'] = (
                        f'Found {len(matched)} matching product(s) under your constraints, fewer than the {filters["requested_count"]} requested. '
                        f'You can compare the {len(matched)} available products, adjust your budget, or cancel.'
                    )
                else:
                    candidate['clarification_question'] = (
                        f'Found only {len(matched)} matching product(s) under your current constraints. Adjust budget/category or cancel.'
                    )
                candidate['filters'] = filters
                candidate['product_ids'] = selected_ids
            else:
                filters['expected_count'] = len(selected_ids)
                candidate['filters'] = filters
                candidate['product_ids'] = selected_ids
                candidate['clarification_needed'] = False
                candidate['clarification_type'] = None
                candidate['clarification_question'] = None
        else:
            if not selected_ids:
                all_products = repo.list_products(workspace_id, limit=100)
                lower = cleaned.lower()
                named = [n.lower() for n in candidate.get('product_names') or []]
                for p in all_products:
                    if p['name'].lower() in lower or p['sku'].lower() in lower or any(n in p['name'].lower() for n in named):
                        selected_ids.append(p['id'])
            if req_count in (2, 3) and len(selected_ids) > req_count:
                selected_ids = selected_ids[:req_count]
            min_required = req_count if req_count in (2, 3) else 2
            if len(selected_ids) < min_required or len(selected_ids) > 3:
                candidate['clarification_needed'] = True
                candidate['clarification_type'] = 'select_products'
                candidate['clarification_question'] = (
                    candidate.get('clarification_question')
                    or f'Select {req_count if req_count in (2, 3) else "2 to 3"} products from the catalogue to compare ({len(selected_ids)} selected).'
                )
                candidate['product_ids'] = selected_ids
            else:
                filters['expected_count'] = len(selected_ids)
                candidate['filters'] = filters
                candidate['product_ids'] = selected_ids
                candidate['clarification_needed'] = False
                candidate['clarification_type'] = None
                candidate['clarification_question'] = None

    candidate.pop('product_names', None)
    candidate.pop('from_ticket_id', None)
    candidate['raw_text'] = cleaned
    candidate['parser_source'] = parser_source
    candidate['model_id'] = model_id if parser_source == 'gemini' else None
    return StructuredIntent(**candidate)
