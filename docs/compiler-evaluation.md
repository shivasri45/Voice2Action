# Voice2Action — Compiler Evaluation Suite

## Dataset

`backend/evals/dataset.json` contains **32** natural-language test cases across English, Hindi, and Hinglish covering:
- Valid manual, daily, weekly, monthly, conditional, and multi-step workflows
- Ambiguous instructions requiring clarification
- Unsupported integrations and one-time schedules
- Adversarial prompt-injection and arbitrary-code attempts

## Running Evaluations

Offline deterministic check (0 API credits):

```powershell
cd backend
$env:PYTHONPATH="."
.\.venv\Scripts\python.exe evals/run_eval.py --mode offline
```

Opt-in live Sarvam LLM evaluation (consumes API credits):

```powershell
cd backend
$env:PYTHONPATH="."
$env:SARVAM_API_KEY="your-real-sarvam-key"
.\.venv\Scripts\python.exe evals/run_eval.py --mode live
```

## Latest Measured Results

- **Offline deterministic check**: 32 dataset cases loaded; golden workflow semantic validity = `True`; invalid workflow rejected = `True`.
- **Live LLM evaluation**: Pending (not executed in automated CI without explicit opt-in).
