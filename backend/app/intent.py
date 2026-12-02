"""Structured intent interpretation: deterministic fast path + Google GenAI SDK + fallback."""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class IntentContextInput(BaseModel):
    current_view: str = 'overview'
    transaction_id: str | None = None
    transaction_reference: str | None = None
    loaded_transactions: bool = False
    product_ids: list[str] = Field(default_factory=list)


class GeminiIntentExtraction(BaseModel):
    """Strict schema returned by Gemini; never includes SQL or executable code."""

    objective: Literal[
        'investigate_payment',
        'triage_failed_payments',
        'monthly_report',
        'compare_products',
        'unsupported',
    ]
    target_entities: list[str] = Field(default_factory=list)
    transaction_reference: str | None = None
    product_names: list[str] = Field(default_factory=list)
    time_range_days: int | None = None
    write_intent: bool = False
    required_outputs: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_question: str | None = None


class StructuredIntent(BaseModel):
    raw_text: str
    objective: Literal[
        'investigate_payment',
        'triage_failed_payments',
        'monthly_report',
        'compare_products',
        'unsupported',
    ]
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


_REF_PATTERN = re.compile(r'\b(PAY-SYN-\d+|ISO-SYN-\d+)\b', re.IGNORECASE)
_DAYS_PATTERN = re.compile(r'\b(\d{1,3})\s*days?\b', re.IGNORECASE)
_GENAI_CLIENTS: dict[str, genai.Client] = {}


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
    ref_hint: str,
    model: str,
    api_key: str,
) -> str | None:
    """Cache pure LLM parse output by normalized goal + view hint (never user/workspace/DB state)."""
    prompt = (
        'You are an intent classifier for a payment & product operations workspace.\n'
        'Extract ONLY structured intent fields matching the JSON schema.\n'
        'Allowed objectives:\n'
        '- investigate_payment: inspect why a specific payment failed\n'
        '- triage_failed_payments: find failed payments in a date range and create tickets for unresolved cases\n'
        '- monthly_report: prepare a summary report for last month / recent period\n'
        '- compare_products: compare payment products\n'
        '- unsupported: anything outside payment & product operations\n'
        'Never generate SQL, code, or action sequences.\n'
        f'UI View: {current_view}; Has Selected Transaction: {has_tx_ctx}; Reference Hint: {ref_hint}.\n'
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
        return response.text or None
    except Exception:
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
        context.transaction_reference or 'none',
        model,
        api_key,
    )
    if not raw_text:
        return None, model
    try:
        return GeminiIntentExtraction.model_validate(json.loads(raw_text)), model
    except Exception:
        return None, model


def _fast_path_parse(text: str, context: IntentContextInput) -> dict[str, Any] | None:
    """Deterministic fast path for unambiguous, canonical requests (<1ms, zero LLM round trip)."""
    lower = text.strip().lower().rstrip('.!?')
    ref_match = _REF_PATTERN.search(text)
    days_match = _DAYS_PATTERN.search(text)

    if lower in ('compare these three products', 'compare 3 products', 'compare products') or (
        lower.startswith('compare ') and len(context.product_ids) == 3
    ):
        return {
            'objective': 'compare_products',
            'target_entities': ['products'],
            'write_intent': False,
            'required_outputs': ['product_comparison'],
            'clarification_needed': False,
        }

    if lower in (
        "prepare a report using last month's data",
        'prepare a report using last month data',
        'prepare monthly report',
        'generate monthly report',
    ):
        return {
            'objective': 'monthly_report',
            'target_entities': ['transactions', 'tickets'],
            'filters': {'period': 'last_30_days'},
            'time_range_days': 30,
            'write_intent': False,
            'required_outputs': ['summary_metrics', 'status_breakdown', 'failure_codes'],
            'clarification_needed': False,
        }

    if (
        ('investigate failed payments' in lower or 'failed payments from the last' in lower)
        and ('create tickets' in lower or 'unresolved' in lower)
    ):
        days = int(days_match.group(1)) if days_match else 7
        return {
            'objective': 'triage_failed_payments',
            'target_entities': ['transactions', 'tickets'],
            'filters': {'status': 'failed', 'unresolved_only': True},
            'time_range_days': days,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
            'clarification_needed': False,
        }

    if ref_match and any(w in lower for w in ('why', 'fail', 'investigate', 'inspect')):
        return {
            'objective': 'investigate_payment',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': context.transaction_id,
            'transaction_reference': ref_match.group(1).upper(),
            'filters': {'status': 'failed'},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
            'clarification_needed': False,
        }

    if lower in ('find why this payment failed', 'why did this payment failed', 'why did this payment fail'):
        return {
            'objective': 'investigate_payment',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': context.transaction_id,
            'transaction_reference': context.transaction_reference,
            'filters': {'status': 'failed'},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
            'clarification_needed': False,
        }

    return None


def _deterministic_fallback_parse(text: str, context: IntentContextInput) -> dict[str, Any]:
    """Narrow fallback parser when Gemini is unavailable or fails."""
    lower = text.strip().lower()
    ref_match = _REF_PATTERN.search(text)
    days_match = _DAYS_PATTERN.search(text)

    if 'compare' in lower and 'product' in lower:
        return {
            'objective': 'compare_products',
            'target_entities': ['products'],
            'write_intent': False,
            'required_outputs': ['product_comparison'],
            'clarification_needed': False,
        }

    if 'report' in lower or 'last month' in lower or 'monthly' in lower or 'summary' in lower:
        return {
            'objective': 'monthly_report',
            'target_entities': ['transactions', 'tickets'],
            'filters': {'period': 'last_30_days'},
            'time_range_days': 30,
            'write_intent': False,
            'required_outputs': ['summary_metrics', 'status_breakdown', 'failure_codes'],
            'clarification_needed': False,
        }

    if ('create' in lower or 'open' in lower or 'ticket' in lower) and (
        'failed' in lower or 'unresolved' in lower or 'days' in lower
    ):
        days = int(days_match.group(1)) if days_match else 7
        return {
            'objective': 'triage_failed_payments',
            'target_entities': ['transactions', 'tickets'],
            'filters': {'status': 'failed', 'unresolved_only': True},
            'time_range_days': days,
            'write_intent': True,
            'required_outputs': ['failed_payments', 'created_tickets'],
            'clarification_needed': False,
        }

    if any(kw in lower for kw in ('why', 'fail', 'investigate', 'reason', 'payment', 'transaction')):
        tx_ref = ref_match.group(1).upper() if ref_match else context.transaction_reference
        return {
            'objective': 'investigate_payment',
            'target_entities': ['transaction', 'ticket'],
            'transaction_id': context.transaction_id,
            'transaction_reference': tx_ref,
            'filters': {'status': 'failed'},
            'write_intent': False,
            'required_outputs': ['failure_code', 'failure_detail', 'ticket_status'],
            'clarification_needed': False,
        }

    return {
        'objective': 'unsupported',
        'target_entities': [],
        'write_intent': False,
        'required_outputs': [],
        'clarification_needed': False,
        'unsupported_reason': (
            'Unsupported intent for the payments & products workspace. Try investigating a failed payment, '
            'triaging failed payments, preparing a monthly report, or comparing 3 products.'
        ),
    }


def interpret_intent(
    text: str,
    context: IntentContextInput,
    repo: Any,
    workspace_id: str,
) -> StructuredIntent:
    """Interpret user objective using fast path or Gemini, then validate entities against DB."""
    cleaned = text.strip()
    if not cleaned:
        return StructuredIntent(
            raw_text=text,
            objective='unsupported',
            clarification_needed=True,
            clarification_type='general',
            clarification_question='Please enter a goal, such as investigating a failed payment or comparing products.',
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
            candidate = {
                'objective': gemini_parsed.objective,
                'target_entities': gemini_parsed.target_entities,
                'transaction_id': context.transaction_id,
                'transaction_reference': gemini_parsed.transaction_reference or context.transaction_reference,
                'product_names': gemini_parsed.product_names,
                'filters': {},
                'time_range_days': gemini_parsed.time_range_days,
                'write_intent': gemini_parsed.write_intent,
                'required_outputs': gemini_parsed.required_outputs,
                'clarification_needed': gemini_parsed.clarification_needed,
                'clarification_question': gemini_parsed.clarification_question,
                'unsupported_reason': (
                    'Unsupported intent for the payments & products workspace.'
                    if gemini_parsed.objective == 'unsupported'
                    else None
                ),
            }
        else:
            parser_source = 'deterministic_fallback'
            candidate = _deterministic_fallback_parse(cleaned, context)

    # Server-side DB entity normalization
    tx_id = candidate.get('transaction_id') or context.transaction_id
    tx_ref = candidate.get('transaction_reference') or context.transaction_reference

    if candidate['objective'] == 'investigate_payment':
        tx_row = None
        if tx_id:
            tx_row = repo.get_transaction(workspace_id, tx_id)
        elif tx_ref:
            tx_row = repo.get_transaction_by_reference(workspace_id, tx_ref)

        if tx_row is None:
            candidate['clarification_needed'] = True
            candidate['clarification_type'] = 'transaction'
            candidate['clarification_question'] = (
                'That payment reference was not found in your authorized workspace. '
                'Select a payment from Transactions or enter a valid reference (e.g. PAY-SYN-1001).'
                if (tx_id or tx_ref)
                else 'Which payment should I inspect? Select one in Transactions or include a reference like PAY-SYN-1001.'
            )
            candidate['transaction_id'] = None
            candidate['transaction_reference'] = None
        else:
            candidate['transaction_id'] = tx_row['id']
            candidate['transaction_reference'] = tx_row['reference']
            candidate['clarification_needed'] = False
            candidate['clarification_type'] = None
            candidate['clarification_question'] = None

    if candidate['objective'] == 'triage_failed_payments' and not candidate.get('time_range_days'):
        candidate['time_range_days'] = 7

    if candidate['objective'] == 'monthly_report' and not candidate.get('time_range_days'):
        candidate['time_range_days'] = 30

    if candidate['objective'] == 'compare_products':
        all_products = repo.list_products(workspace_id)
        selected_ids = list(dict.fromkeys(context.product_ids))
        if not selected_ids:
            lower = cleaned.lower()
            named = [n.lower() for n in candidate.get('product_names') or []]
            for p in all_products:
                pname = p['name'].lower()
                psku = p['sku'].lower()
                if pname in lower or psku in lower or any(n in pname for n in named):
                    selected_ids.append(p['id'])
        valid_ids = {p['id'] for p in all_products}
        selected_ids = [pid for pid in selected_ids if pid in valid_ids]

        if len(selected_ids) != 3:
            candidate['clarification_needed'] = True
            candidate['clarification_type'] = 'select_products'
            candidate['clarification_question'] = (
                f'Select 3 products from the workspace catalogue to compare ({len(selected_ids)} selected).'
            )
            candidate['product_ids'] = selected_ids
        else:
            candidate['product_ids'] = selected_ids
            candidate['clarification_needed'] = False
            candidate['clarification_type'] = None
            candidate['clarification_question'] = None

    candidate.pop('product_names', None)
    candidate['raw_text'] = cleaned
    candidate['parser_source'] = parser_source
    candidate['model_id'] = model_id if parser_source == 'gemini' else None
    return StructuredIntent(**candidate)
