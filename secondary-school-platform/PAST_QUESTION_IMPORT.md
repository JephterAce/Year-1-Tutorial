# Past-question import format (admin)

Think Tank ships **original practice questions in JAMB/WAEC style** — not
copied past questions. Actual JAMB/WAEC past questions are copyrighted;
only import them when Think Tank holds a licence/permission for them.

To add licensed questions, add a JSON file under `backend/exam_questions/`
(same shape as the seeded files) or append to an existing subject file:

```json
{
  "label": "Licensed past questions",
  "subject": "Biology",
  "subject_slug": "biology",
  "questions": [
    {
      "id": "biology-jamb-2024-001",
      "exam": "JAMB",
      "year_style": 2024,
      "topic": "Ecology",
      "prompt": "Question text",
      "options": ["A", "B", "C", "D"],
      "answer_index": 0,
      "explanation": "Why A is correct",
      "source": "Licence/reference for this question",
      "licence": "Licence name or permission reference"
    }
  ]
}
```

Rules: unique `id`, exactly 4 options, `answer_index` 0–3, `exam` JAMB or
WAEC, and `source` + `licence` filled in for every real past question.
The test centre picks questions up automatically on restart/deploy.
Year folders run JAMB 1978–2026 and WAEC 1952–2026; years without licensed
questions fall back to the subject's original practice pool, clearly labelled.
