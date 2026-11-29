---
name: explain-back
description: Runs a 5-question interview-style learning check after a workstream, grading 0-5 with one-line corrections and tracking weak concepts across days.
---

# Explain-Back Coaching Skill

Use this skill after completing a workstream (or at the end of a lab) to verify deep operational mastery.

## Protocol
1. **Learning Note First**: Ensure `docs/learning/WNN-<topic>.md` exists (problem, one-line mental model, failure modes, measurement, code pointers).
2. **One Question at a Time**:
   - Ask 5 concise, interview-style questions (mix of the current workstream's patterns + any open items on the weak-concept tracker).
   - Wait for the user's answer in their own words (flag copy-pasted docstrings).
3. **Grade & Correct**:
   - Score each answer `0–5`.
   - Give a crisp **one-line correction or refinement**.
   - Any score `< 4/5` goes onto the running weak-concept list to be re-asked on a later day.
4. **Clearance Rule**:
   - Core interview concepts require `>= 4/5` **twice on different days** before being cleared from the tracker.
