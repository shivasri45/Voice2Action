# Voice2Action — End-to-End Hackathon Demonstration Guide

1. **Create**: In the **Compiler** tab, enter or speak:
   *"Har Monday subah 10 baje GitHub issues check karo aur agar 5 se zyada hain toh Telegram par alert bhejo."*
   Compile and save the draft workflow.
2. **Modify (Patch)**: Open the workflow, go to **Edit with AI (Patch) & Versions**, and enter/speak:
   *"Monday ki jagah Friday kar do aur limit 10 kar do."*
   Review the semantic diff and amber/green graph preview, then **Confirm & Save New Version**.
3. **Simulate (What-If)**: Open **Simulate & What-If**, set Scenario A = `3` issues and Scenario B = `15` issues, and click **Compare What-If Scenarios (A vs B)**. Confirm Scenario A skips Telegram and Scenario B proposes it without sending.
4. **Approve & Execute**: Return to **Execution & Schedule Monitor**, acknowledge external side effects, click **Approve Version**, and click **Run Workflow Manually**.
5. **Verify & Explain**: Inspect the step timeline and provider confirmation, download the **JSON Receipt**, click **Explain with Sarvam** (Hinglish/Hindi/English), and click **Listen (Bulbul)** for audio playback.
