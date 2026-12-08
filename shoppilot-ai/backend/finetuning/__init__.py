"""Fine-tuning support — dataset export + external run tracking.

ShopPilot does not run training itself; it prepares the data and tracks the
runs you execute on a provider (e.g. OpenAI fine-tuning API).

``dataset_export.py``
    Export tenant conversations (customer/assistant pairs) and evaluation
    reference data to JSONL in OpenAI fine-tune chat format. Guardrails
    already masked PII at ingestion time, so exports are safe by design;
    a final redaction pass runs anyway (defense in depth).

``runs.py``
    JSON registry of fine-tune runs (base model, dataset, status, metrics)
    so the admin can track what was trained, on which data, and what it
    produced. Registered runs do not modify live model configs — the admin
    promotes a fine-tuned model explicitly in AI Providers → Models.
"""

from __future__ import annotations

from finetuning.dataset_export import DatasetExporter, redact_text
from finetuning.runs import FineTuneRun, RunRegistry

__all__ = ["DatasetExporter", "FineTuneRun", "RunRegistry", "redact_text"]
