import json
import os
import re
from typing import Any, Dict, Optional

import google.generativeai as genai

_configured_key: Optional[str] = None

MODELS = {
    "gemini-3.1-flash-lite": "Fastest - answers in about a second (recommended)",
    "gemini-3-flash-preview": "Balanced speed and accuracy",
    "gemini-flash-latest": "Current Flash alias (slow: reasons before answering)",
    "gemini-pro-latest": "Strongest reasoning (needs a paid quota)",
}

# Google retires dated model names (2.0/2.5 already refuse new keys), so the
# defaults can be overridden from the environment without a code change.
DEFAULT_MODEL = os.getenv("GEMINI_DEFAULT_MODEL", "gemini-3.1-flash-lite")
COMPLEX_MODEL = os.getenv("GEMINI_COMPLEX_MODEL", "gemini-3.1-flash-lite")
CHEAP_MODEL = os.getenv("GEMINI_CHEAP_MODEL", "gemini-3.1-flash-lite")
for _m in (DEFAULT_MODEL, COMPLEX_MODEL, CHEAP_MODEL):
    MODELS.setdefault(_m, "Configured via environment")

# Tried in order when the requested model is retired, out of quota or too slow.
FALLBACK_MODELS = ["gemini-3.1-flash-lite", "gemini-3-flash-preview",
                   "gemini-flash-latest"]
REQUEST_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "25"))

MISSING_KEY_MESSAGE = (
    "GEMINI_API_KEY is not set. Add it to backend/.env and restart the server."
)


class LLMNotConfigured(RuntimeError):
    pass


def _ensure_configured():
    """Configure the SDK lazily so a key added after import is still picked up."""
    global _configured_key
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise LLMNotConfigured(MISSING_KEY_MESSAGE)
    if key != _configured_key:
        genai.configure(api_key=key)
        _configured_key = key


def is_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def resolve_model(model_name: Optional[str], fallback: str = DEFAULT_MODEL) -> str:
    """Only ever hand the API a model we know about."""
    if model_name and model_name in MODELS:
        return model_name
    return fallback if fallback in MODELS else DEFAULT_MODEL


def select_model(query_complexity: str = "simple") -> str:
    if query_complexity == "complex":
        return COMPLEX_MODEL
    return DEFAULT_MODEL


def _is_model_missing(exc: Exception) -> bool:
    msg = str(exc).lower()
    if "quota" in msg or "429" in msg or "deadline" in msg or "timeout" in msg             or "timed out" in msg:
        return True
    return ("404" in msg or "not found" in msg or "not supported" in msg
            or "no longer available" in msg) and "model" in msg


def _generate(model_name: str, prompt: str) -> str:
    _ensure_configured()
    candidates = [model_name] + [m for m in FALLBACK_MODELS if m != model_name]
    last_error: Optional[Exception] = None
    for name in candidates:
        try:
            model = genai.GenerativeModel(name)
            response = model.generate_content(
                prompt, request_options={"timeout": REQUEST_TIMEOUT})
        except Exception as e:
            if _is_model_missing(e):
                last_error = e
                continue
            raise
        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise RuntimeError("The model returned an empty response.")
        return text.strip()
    raise last_error or RuntimeError("No Gemini model is available.")


def _strip_sql_fence(text: str) -> str:
    """Pull the SQL out of whatever wrapping the model added."""
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    if fenced:
        text = fenced.group(1)
    text = text.strip()
    # Occasionally the model prefixes a bare label.
    text = re.sub(r"^(?:sql|query)\s*:\s*", "", text, flags=re.I).strip()
    return text.rstrip(";").strip()


def _parse_json(text: str) -> Dict[str, Any]:
    """Parse a JSON reply, tolerating fences and surrounding prose."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if fenced:
        text = fenced.group(1)
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError("Model did not return valid JSON")


def generate_sql(natural_language: str, schema_context: str, db_type: str,
                 conversation_history: list = None,
                 model_name: str = None) -> Dict[str, Any]:
    if not model_name:
        complexity = "complex" if len(natural_language.split()) > 20 else "simple"
        model_name = select_model(complexity)
    model_name = resolve_model(model_name)

    history_text = ""
    if conversation_history:
        turns = []
        for h in conversation_history[-3:]:
            if not isinstance(h, dict):
                continue
            question = h.get("question")
            sql = h.get("sql")
            if question and sql:
                turns.append(f"Q: {question}\nSQL: {sql}")
        if turns:
            history_text = ("\nPrevious conversation context:\n"
                            + "\n".join(turns) + "\n")

    schema_context = schema_context or "(no schema information available)"

    prompt = f"""You are an expert SQL assistant for {db_type} databases.
{history_text}
Relevant database schema:
{schema_context}

User question: {natural_language}

Generate a valid {db_type} SQL query using only the tables and columns above.
You cannot see stored values, so compare text filters case-insensitively
(for example LOWER(column) = 'value').
Return ONLY the SQL query, no explanation, no markdown, no code blocks.
SQL:"""

    try:
        sql = _strip_sql_fence(_generate(model_name, prompt))
        if not sql:
            return {"success": False, "error": "The model did not return a query."}
        return {"success": True, "sql": sql, "model_used": model_name}
    except LLMNotConfigured as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        return {"success": False, "error": str(e)}


def validate_and_correct_sql(sql: str, schema_context: str, db_type: str,
                             error_message: str = None,
                             model_name: str = None) -> Dict[str, Any]:
    model_name = resolve_model(model_name, COMPLEX_MODEL)

    error_context = f"\nThe database rejected it with: {error_message}" if error_message else ""
    prompt = f"""You are an expert {db_type} SQL validator and corrector.

Database schema:
{schema_context}

SQL to validate and correct:
{sql}
{error_context}

Check for:
1. Syntax errors
2. Non-existent tables or columns
3. Wrong {db_type} dialect
4. Unsafe operations (DROP DATABASE, TRUNCATE without WHERE, etc.)

Return a JSON object with:
- "valid": true/false
- "corrected_sql": the corrected SQL (same as input if already valid)
- "issues": list of issues found, as plain strings
- "is_safe": true/false

Return ONLY the JSON, no markdown."""

    fallback = {"success": False, "valid": True, "corrected_sql": sql,
                "issues": [], "is_safe": True}
    try:
        result = _parse_json(_generate(model_name, prompt))
    except LLMNotConfigured as e:
        return {**fallback, "error": str(e)}
    except Exception as e:
        return {**fallback, "error": str(e)}

    corrected = result.get("corrected_sql") or sql
    if isinstance(corrected, str):
        corrected = _strip_sql_fence(corrected) or sql
    else:
        corrected = sql
    return {
        "success": True,
        "valid": bool(result.get("valid", True)),
        "corrected_sql": corrected,
        "issues": _as_string_list(result.get("issues")),
        "is_safe": bool(result.get("is_safe", True)),
    }


def optimize_sql(sql: str, db_type: str, schema_context: str,
                 model_name: str = None) -> Dict[str, Any]:
    model_name = resolve_model(model_name, CHEAP_MODEL)
    prompt = f"""You are a {db_type} query optimization expert.

Schema context:
{schema_context}

Original SQL:
{sql}

Optimize this query for performance without changing its results.
Return JSON with:
- "optimized_sql": the optimized query
- "changes": list of optimizations made, as plain strings
- "explanation": brief explanation

Return ONLY the JSON, no markdown."""

    fallback = {"success": False, "optimized_sql": sql, "changes": [],
                "explanation": ""}
    try:
        result = _parse_json(_generate(model_name, prompt))
    except LLMNotConfigured as e:
        return {**fallback, "error": str(e)}
    except Exception as e:
        return {**fallback, "error": str(e)}

    optimized = result.get("optimized_sql") or sql
    if isinstance(optimized, str):
        optimized = _strip_sql_fence(optimized) or sql
    else:
        optimized = sql
    return {
        "success": True,
        "optimized_sql": optimized,
        "changes": _as_string_list(result.get("changes")),
        "explanation": str(result.get("explanation") or ""),
    }


def explain_sql(sql: str, natural_language: str,
                model_name: str = None) -> Dict[str, Any]:
    model_name = resolve_model(model_name, CHEAP_MODEL)
    prompt = f"""Explain this SQL query in simple, non-technical language.

Original question: {natural_language}
SQL: {sql}

Return JSON with:
- "summary": one sentence summary
- "steps": list of what the query does step by step, as plain strings
- "tables_used": list of tables accessed

Return ONLY the JSON, no markdown."""

    fallback = {"success": False, "summary": "", "steps": [], "tables_used": []}
    try:
        result = _parse_json(_generate(model_name, prompt))
    except LLMNotConfigured as e:
        return {**fallback, "error": str(e)}
    except Exception as e:
        return {**fallback, "error": str(e)}

    return {
        "success": True,
        "summary": str(result.get("summary") or ""),
        "steps": _as_string_list(result.get("steps")),
        "tables_used": _as_string_list(result.get("tables_used")),
    }


def _as_string_list(value) -> list:
    """The model sometimes returns dicts or a bare string where a list is asked for."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        return [f"{k}: {v}" for k, v in value.items()]
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                out.append(", ".join(f"{k}: {v}" for k, v in item.items()))
            else:
                out.append(str(item))
        return out
    return [str(value)]


def narrate_result(digest: Dict[str, Any], model_name: str = None) -> Dict[str, Any]:
    """Short narrative + follow-up questions for a result digest."""
    model_name = resolve_model(model_name, CHEAP_MODEL)
    prompt = f"""You are a data analyst. A user asked a question of their database
and got a result. Using ONLY the digest below, write a short plain-English
takeaway and suggest follow-up questions they could ask next.

Digest (JSON):
{json.dumps(digest, default=str)[:6000]}

Return JSON with:
- "narrative": 2-3 sentences describing the key takeaway, citing real numbers
- "follow_ups": list of up to 3 natural-language follow-up questions

Return ONLY the JSON, no markdown."""
    try:
        result = _parse_json(_generate(model_name, prompt))
    except Exception as e:
        return {"success": False, "error": str(e)}
    return {
        "success": True,
        "narrative": str(result.get("narrative") or ""),
        "follow_ups": _as_string_list(result.get("follow_ups"))[:3],
    }
