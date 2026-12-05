"""Quiz Showdown's Google ADK agents (ARCHITECTURE section 3): the question writer, the fact checker, the host and
the contestants, each an ADK `LlmAgent` with a validated JSON reply, no tools and `include_contents="none"` (it sees
only the input it is given, never a session history). Every agent has a practice model (an ADK `BaseLlm` that answers
without any network call) and, later, the OpenAI model through LiteLLM; the code path is the same for both.

Modules and what they may reach (tests check the contestant's side):
- schemas.py, run.py: shared, import nothing from the app but the public question type;
- contestant.py, practice_contestant.py: the contestant's side; never the writer, the bank, the key store or scoring;
- question_writer.py, practice_writer.py, checker.py, practice_checker.py, host.py, practice_host.py: the other
  agents; the practice writer and checker read the bank (the writer is where questions come from, and a fact checker
  is meant to know facts);
- models.py: which model each agent gets; pipeline.py: one game prepared by all of them, used by the service.
"""
