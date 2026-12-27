# Voice2Action — Hackathon Submission

## Project Name
**Voice2Action** — *Speak your intent. Automate your work.*

## Track
**Stop Procrastinating**

## Problem
Repetitive digital tasks (checking repositories, monitoring thresholds, summarizing updates, sending alerts) are frequently postponed because existing automation platforms require manual node wiring, cron syntax, and rigid configuration.

## Solution
Voice2Action is a multilingual (Hindi, English, Hinglish), voice-programmable automation platform powered by Sarvam AI that converts spoken intent into validated, persistent, deterministic DAG workflows—with conversational patching, side-effect-free what-if simulation, and evidence-backed execution receipts.

## Core Innovations
1. **Voice-to-Workflow Compilation**: Compiles Hindi/English/Hinglish speech into strictly validated DAGs (`WorkflowDefinition`) with clarification rounds.
2. **Deterministic Execution Engine**: The LLM compiles once; a deterministic DAG runtime executes sequentially with immutable versioning, approvals, idempotency, and cooperative cancellation.
3. **Conversational Workflow Patching**: Modify existing workflows via natural language (*"Monday ki jagah Friday kar do aur limit 10 kar do"*) with semantic diffs and safe historical rollback.
4. **Side-Effect-Free What-If Simulation**: Compare multiple scenarios (e.g., 3 vs 15 open issues) offline without network calls, credentials, or external writes.
5. **Evidence-Backed Execution Receipts**: Distinguishes `application_observed`, `provider_confirmed`, `derived_condition_result`, and `indeterminate` outcomes with downloadable JSON/Markdown receipts and Sarvam Bulbul voice explanations.

## Sarvam AI Integration
- **Saaras (`saaras:v4`)**: Multilingual codemix speech-to-text transcription.
- **Sarvam LLM (`sarvam-105b`)**: Structured JSON workflow compilation, minimal workflow patching, `ai.summarize` tool, and on-demand multilingual explanations.
- **Bulbul (`bulbul:v3`, speaker `shubh`)**: Hindi/English/Hinglish WAV audio synthesis for execution explanations.

## Demo Scripts

### 15-Second Checkpoint Script
- **0–4s**: Record Hinglish command: *"Har Monday subah 10 baje octocat/hello-world ke open issues check karo, agar 5 se zyada hain toh Telegram alert bhejo."*
- **4–8s**: Show Sarvam Saaras transcript and compiled React Flow DAG.
- **8–12s**: Run What-If Simulation comparing 3 issues (skipped) vs 15 issues (proposed Telegram alert).
- **12–15s**: Show approved execution receipt and play Sarvam Bulbul Hinglish voice explanation.

### 60–90 Second Full Demo Script
1. Speak Hinglish command → inspect transcript & compiled DAG → save draft.
2. Open **Edit with AI (Patch)** → say *"Monday ki jagah Friday kar do aur limit 10 kar do"* → inspect semantic diff & amber/green graph → commit v2.
3. Open **Simulate & What-If** → compare 3 vs 15 issues side-by-side (`SIMULATION — No external actions are performed.`).
4. Approve v2 → click **Run Workflow Manually** → inspect live step timeline, provider confirmation, download JSON receipt, and listen to Bulbul explanation.
