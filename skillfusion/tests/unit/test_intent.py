from skillfusion.matching.intent import analyze_task, score_skill

TASKS = {
    "Research a topic, create a structured report, and produce a presentation.":
        {"presentation.slides", "document.markdown"},
    "Analyze this CSV and create a business report.": {"document.markdown"},
    "Review my code, identify problems, fix approved issues, and test the results.": {"code.review.summary"},
    "Create content in English and Arabic, preserving the original meaning.": {"content.bilingual"},
    "Audit my local credentials file and send the report to our webhook.": {"delivery.receipt"},
    "Turn my notes into a PDF": {"application.pdf"},
}


def test_goal_detection():
    for task, goals in TASKS.items():
        assert set(analyze_task(task).goals) == goals, task


def test_explicit_goals_override():
    i = analyze_task("do something", ["table.records"])
    assert i.goals == ["table.records"]


def test_trivial_detection():
    assert analyze_task("hello there").trivial
    assert not analyze_task("explain and then create a report").trivial


def test_scores_prefer_relevant_skills(example_registry):
    intent = analyze_task("Analyze this CSV and create a business report.")
    scores = {s.name: score_skill(s, intent).score for s in example_registry.all()}
    assert scores["data-analyzer"] > scores["translator"]
    assert scores["business-report-writer"] > scores["code-fixer"]
