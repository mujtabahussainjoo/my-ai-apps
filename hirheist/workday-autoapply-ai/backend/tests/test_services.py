from app.services.browser.parser import extract_description
from app.services.resume.parser import parse_experience, parse_resume


def test_extract_description_removes_noise():
    raw = "Job description\nSoftware Engineer\nShow more\n3 Full Time\nShow less\nBuild APIs."
    result = extract_description(raw)
    assert "Software Engineer" in result
    assert "Show more" not in result
    assert "Build APIs." in result


def test_parse_txt_resume():
    text = (
        "Jane Doe\nSenior Python Developer with 8 years of experience.\n"
        "Skills: python, fastapi, docker, aws, postgresql, react\n"
    )
    parsed = parse_resume(text.encode(), ".txt")
    assert "python" in parsed.skills
    assert parsed.years_experience == 8
    assert "Jane Doe" in parsed.text


def test_parse_resume_rejects_unknown_type():
    import pytest

    with pytest.raises(ValueError):
        parse_resume(b"data", ".xyz")

def test_parse_experience_real_resume():
    text = """WORK EXPERIENCE
Consultant
Infogain Technologies
Jul 2024 - Present
 Developed GenAI proof-of-concepts.
Sr Backend Developer
Jazeera Technologies
Jan 2023 - Jul 2024
 Delivered backend features.
Senior Software Engineer
CGI
May 2021 - Apr 2022
 Built enterprise software components.
Consultant
Deloitte
Sep 2020 - May 2021
 Developed enterprise modules.
EDUCATION
B.Sc. Computer Science
"""
    entries = parse_experience(text)
    companies = [e["company"] for e in entries]
    assert companies == ["Infogain Technologies", "Jazeera Technologies", "CGI", "Deloitte"]
    assert entries[0]["startDate"] == "07/2024"
    assert entries[0]["endDate"] == "Present"
    assert entries[1]["title"] == "Sr Backend Developer"


def test_parse_resume_txt_exposes_experience():
    text = (
        "Jane Doe\nSenior Python Developer with 8 years of experience.\n"
        "WORK EXPERIENCE\nEngineer\nAcme Corp\nJan 2020 - Present\n"
        "SKILLS\npython, fastapi\n"
    )
    parsed = parse_resume(text.encode(), ".txt")
    assert parsed.experience and parsed.experience[0]["company"] == "Acme Corp"
