"""Plain-English insights about a query result.

Statistics are always computed locally (so they work with no API key and are
exact); Gemini, when configured, adds a short narrative and follow-up
questions on top of a compact digest of the result - never the full table.
"""
import statistics
from typing import Any, Dict, List

from app.services import llm_service

MAX_SAMPLE_ROWS = 15


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def column_stats(columns: List[str], rows: List[list]) -> List[Dict[str, Any]]:
    stats = []
    for i, name in enumerate(columns):
        values = [r[i] for r in rows if i < len(r)]
        present = [v for v in values if v is not None]
        entry: Dict[str, Any] = {
            'column': name,
            'nulls': len(values) - len(present),
            'distinct': len({str(v) for v in present}),
        }
        if present and all(_is_number(v) for v in present):
            entry.update({
                'type': 'number',
                'min': min(present), 'max': max(present),
                'sum': round(sum(present), 4),
                'mean': round(statistics.fmean(present), 4),
                'median': round(statistics.median(present), 4),
            })
        else:
            entry['type'] = 'text'
            counts: Dict[str, int] = {}
            for v in present:
                counts[str(v)] = counts.get(str(v), 0) + 1
            entry['top'] = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
        stats.append(entry)
    return stats


def _heuristic_findings(row_count: int, stats: List[dict]) -> List[str]:
    findings = [f'The query returned {row_count:,} row{"" if row_count == 1 else "s"}.']
    for s in stats:
        if s['type'] == 'number' and row_count > 1:
            findings.append(
                f"{s['column']}: ranges {s['min']:,} to {s['max']:,} "
                f"(average {s['mean']:,}, total {s['sum']:,}).")
        elif s['type'] == 'text' and s.get('top') and row_count > 1 \
                and s['distinct'] < row_count:
            value, n = s['top'][0]
            findings.append(f"{s['column']}: most common value is “{value}” ({n}×).")
        if s['nulls']:
            findings.append(f"{s['column']} has {s['nulls']} empty value(s).")
    return findings[:8]


def build_insights(question: str, columns: List[str], rows: List[list],
                   use_ai: bool = True) -> Dict[str, Any]:
    stats = column_stats(columns, rows)
    result: Dict[str, Any] = {
        'success': True,
        'stats': stats,
        'findings': _heuristic_findings(len(rows), stats),
        'narrative': '',
        'follow_ups': [],
        'ai': False,
    }
    if not (use_ai and rows and llm_service.is_configured()):
        return result

    digest = {
        'question': question,
        'columns': columns,
        'row_count': len(rows),
        'column_stats': stats,
        'sample_rows': rows[:MAX_SAMPLE_ROWS],
    }
    ai = llm_service.narrate_result(digest)
    if ai.get('success'):
        result['narrative'] = ai['narrative']
        result['follow_ups'] = ai['follow_ups']
        result['ai'] = True
    return result
