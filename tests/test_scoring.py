from job_agent.scoring import check_bullet, fit_score, quote_in_resume, verify_requirements

RESUME = """Data Scientist Intern, Acme Corp
- Designed A/B tests for a checkout flow, lifting conversion by 4.2%
- Built Python and SQL pipelines on BigQuery serving 3 teams"""


def test_quote_found_exact_and_near():
    assert quote_in_resume("Built Python and SQL pipelines on BigQuery", RESUME)
    assert quote_in_resume("Built Python and SQL\n pipelines — on BigQuery", RESUME)


def test_quote_rejects_invented_text():
    assert not quote_in_resume("Led a team of 12 engineers at Google", RESUME)
    assert not quote_in_resume("", RESUME)


def test_unverified_evidence_is_downgraded():
    reqs = [
        {"requirement": "SQL", "importance": "must_have", "match_level": "strong",
         "evidence_quote": "Python and SQL pipelines on BigQuery"},
        {"requirement": "Spark", "importance": "must_have", "match_level": "strong",
         "evidence_quote": "Scaled Spark jobs to 10TB"},
    ]
    out = verify_requirements(reqs, RESUME)
    assert out[0]["match_level"] == "strong"
    assert out[1]["match_level"] == "none"


def test_fit_score_weights():
    reqs = [
        {"importance": "must_have", "match_level": "strong"},
        {"importance": "must_have", "match_level": "none"},
        {"importance": "nice_to_have", "match_level": "partial"},
    ]
    s = fit_score(reqs)
    # earned = 2*1 + 2*0 + 1*0.5 = 2.5 ; possible = 5
    assert s["score"] == 50
    assert s["must_have_coverage"] == 50
    assert s["nice_to_have_coverage"] == 50


def test_bullet_with_invented_number_is_flagged():
    good = check_bullet({"source_quote": "lifting conversion by 4.2%",
                         "tailored": "Ran A/B tests that lifted checkout conversion 4.2%"}, RESUME)
    bad = check_bullet({"source_quote": "lifting conversion by 4.2%",
                        "tailored": "Ran 30 A/B tests that lifted conversion 4.2%"}, RESUME)
    assert good["grounded"]
    assert not bad["grounded"] and "30" in bad["issues"][-1]
