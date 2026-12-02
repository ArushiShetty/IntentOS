"""Structured intent interpretation using Google GenAI SDK + deterministic fallback."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


class IntentContextInput(BaseModel):
    current_view: str = 'overview'
    transaction_id: str | None = None
    transaction_reference: str | None = None
    loaded_transactions: bool = False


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
    filters: dict[str, Any] = Field(default_factory=dict)
    time_range_days: int | None = None
    write_intent: bool = False
    required_outputs: list[str] = Field(default_factory=list)
    clarification_needed: bool = False
    clarification_question: str | None = None
    unsupported_reason: str | None = None
    planned_placeholder: bool = False
    parser_source: Literal['gemini', 'deterministic_fallback'] = 'deterministic_fallback'
    model_id: str | None = None


_REF_PATTERN = re.compile(r'\b(PAY-SYN-\d+|ISO-SYN-\d+)\b', re.IGNORECASE)
_DAYS_PATTERN = re.compile(r'\b(\d{1,3})\s*days?\b', re.IGNORECASE)


def _try_gemini_extract(text: str, context: IntentContextInput) -> tuple[GeminiIntentExtraction | None, str | None]:
    """Call Google GenAI SDK with structured output; never send sensitive customer/payment PII."""
    api_key = (os.getenv('GEMINI_API_KEY') or '').strip()
    if not api_key:
        return None, None
    model = (os.getenv('GEMINI_MODEL') or 'gemini-2.5-flash').strip()

    prompt = (
        'You are an intent classifier for a payment operations workspace.\n'
        'Extract ONLY structured intent fields matching the JSON schema.\n'
        'Allowed objectives:\n'
        '- investigate_payment: inspect why a specific payment failed\n'
        '- triage_failed_payments: find failed payments in a date range and create tickets for unresolved cases\n'
        '- monthly_report: prepare a summary report for last month / recent period\n'
        '- compare_products: user asks to compare products\n'
        '- unsupported: anything outside payment operations\n'
        'Never generate SQL, code, or action sequences.\n'
        f'UI View: {context.current_view}; Has Selected Transaction: {bool(context.transaction_id)}; '
        f'Reference Hint: {context.transaction_reference or "none"}.\n'
        f'User Goal: {text}'
    )

    try:
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=15000))
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type='application/json',
                response_schema=GeminiIntentExtraction,
            ),
        )
        raw_text = response.text or ''
        parsed = GeminiIntentExtraction.model_validate(json.loads(raw_text))
        return parsed, model
    except Exception:
        return None, model


def _deterministic_parse(text: str, context: IntentContextInput) -> dict[str, Any]:
    """Narrow, predictable rule-based parser used when Gemini is absent, rate-limited, or fails."""
    lower = text.strip().lower()
    ref_match = _REF_PATTERN.search(text)
    days_match = _DAYS_PATTERN.search(text)

    if 'compare' in lower and 'product' in lower:
        return {
            'objective': 'compare_products',
            'target_entities': ['product'],
            'write_intent': False,
            'required_outputs': ['product_comparison'],
            'clarification_needed': False,
            'planned_placeholder': True,
            'unsupported_reason': (
                'Product catalog data is not implemented in this payments/tickets MVP. '
                'Marked as a planned P1 placeholder.'
            ),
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
            'Unsupported intent for the payments & tickets domain. Try investigating a failed payment, '
            'triaging failed payments from the last 7 days, or preparing a monthly report.'
        ),
    }


def interpret_intent(
    text: str,
    context: IntentContextInput,
    repo: Any,
    workspace_id: str,
) -> StructuredIntent:
    """Interpret user objective via Gemini (when configured) or deterministic fallback, then validate against DB."""
    cleaned = text.strip()
    if not cleaned:
        return StructuredIntent(
            raw_text=text,
            objective='unsupported',
            clarification_needed=True,
            clarification_question='Please enter a goal, such as investigating a failed payment or triaging recent failures.',
        )

    gemini_parsed, model_id = _try_gemini_extract(cleaned, context)
    parser_source: Literal['gemini', 'deterministic_fallback'] = 'deterministic_fallback'
    candidate = _deterministic_parse(cleaned, context)

    if gemini_parsed is not None:
        parser_source = 'gemini'
        candidate = {
            'objective': gemini_parsed.objective,
            'target_entities': gemini_parsed.target_entities,
            'transaction_id': context.transaction_id,
            'transaction_reference': gemini_parsed.transaction_reference or context.transaction_reference,
            'filters': {},
            'time_range_days': gemini_parsed.time_range_days,
            'write_intent': gemini_parsed.write_intent,
            'required_outputs': gemini_parsed.required_outputs,
            'clarification_needed': gemini_parsed.clarification_needed,
            'clarification_question': gemini_parsed.clarification_question,
            'unsupported_reason': (
                'Unsupported intent for the payments & tickets domain.'
                if gemini_parsed.objective == 'unsupported'
                else None
            ),
        }

    # Server-side entity normalization & DB validation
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
            candidate['clarification_question'] = (
                'That payment ID or reference was not found in your authorized workspace. '
                'Select a failed payment from Transactions or include a valid reference (e.g. PAY-SYN-1001).'
                if (tx_id or tx_ref)
                else 'Which payment should I inspect? Open a payment in Transactions or include a reference like PAY-SYN-1001.'
            )
            candidate['transaction_id'] = None
            candidate['transaction_reference'] = None
        else:
            candidate['transaction_id'] = tx_row['id']
            candidate['transaction_reference'] = tx_row['reference']
            candidate['clarification_needed'] = False
            candidate['clarification_question'] = None

    if candidate['objective'] == 'triage_failed_payments' and not candidate.get('time_range_days'):
        candidate['time_range_days'] = 7

    if candidate['objective'] == 'monthly_report' and not candidate.get('time_range_days'):
        candidate['time_range_days'] = 30

    if candidate['objective'] == 'compare_products':
        candidate['planned_placeholder'] = True
        candidate['write_intent'] = False
        candidate['unsupported_reason'] = (
            'Product comparison is a planned P1 placeholder and is not backed by product data yet.'
        )

    candidate['raw_text'] = cleaned
    candidate['parser_source'] = parser_source
    candidate['model_id'] = model_id if parser_source == 'gemini' else None
    return StructuredIntent(**candidate)
