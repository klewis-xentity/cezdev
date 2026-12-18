"""Average completed submission grades from multiple port/model evaluations."""

import argparse
import json
import math
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))
from compute_final_grade import get_letter_grade
from grade_submission_by_port_model import parse_endpoints
from grade_submission_c2 import write_result


def validate_final_grade(grade, source):
    if not isinstance(grade, dict) or not isinstance(grade.get("criteria"), dict) or not grade["criteria"]:
        raise ValueError(f"{source}: missing final grade or criteria")
    total = grade.get("numeric_grade")
    if type(total) not in (int, float) or not math.isfinite(total) or not 0 <= total <= 100:
        raise ValueError(f"{source}: invalid final numeric grade")
    if grade.get("letter_grade") != get_letter_grade(total):
        raise ValueError(f"{source}: invalid final letter grade")
    weight_sum = 0
    weighted_sum = 0
    for name, criterion in grade["criteria"].items():
        if not isinstance(name, str) or not name or not isinstance(criterion, dict):
            raise ValueError(f"{source}: invalid criterion {name!r}")
        numeric = criterion.get("numeric_grade")
        weight = criterion.get("weight")
        weighted = criterion.get("weighted_numeric_grade")
        if (type(numeric) not in (int, float) or not math.isfinite(numeric) or not 0 <= numeric <= 100 or
                type(weight) not in (int, float) or not math.isfinite(weight) or not 0 < weight <= 1 or
                type(weighted) not in (int, float) or not math.isfinite(weighted) or
                not math.isclose(weighted, numeric * weight, rel_tol=1e-9, abs_tol=1e-9)):
            raise ValueError(f"{source}: invalid grade or weight for criterion {name}")
        if criterion.get("letter_grade") != get_letter_grade(numeric):
            raise ValueError(f"{source}: invalid letter grade for criterion {name}")
        weight_sum += weight
        weighted_sum += weighted
    if not math.isclose(weight_sum, 1, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError(f"{source}: criterion weights must sum to 1")
    if not math.isclose(total, weighted_sum, rel_tol=1e-9, abs_tol=1e-9):
        raise ValueError(f"{source}: final grade does not match weighted criteria")


def human_grade_results(submission_id, data_directory, machine_average):
    source = data_directory / "grades.json"
    with source.open(encoding="utf-8") as stream:
        submissions = json.load(stream)
    if not isinstance(submissions, dict):
        raise ValueError(f"{source}: expected an object of submission grades")
    submission = submissions.get(submission_id)
    if submission is not None and not isinstance(submission, dict):
        raise ValueError(f"{source}: invalid human grades for submission {submission_id}")

    criteria = machine_average["criteria"]
    scores_by_criterion = {}
    human_letters = {}
    for name in criteria:
        human_name = "correctness" if name == "program_correctness" else name
        record = submission.get(human_name) if submission is not None else None
        if record is None:
            scores_by_criterion[name] = {}
            continue
        if not isinstance(record, dict) or not isinstance(record.get("num_grades"), dict):
            raise ValueError(f"{source}: invalid human grades for criterion {human_name}")
        scores = record["num_grades"]
        letters = record.get("let_grades")
        if not isinstance(letters, dict) or scores.keys() != letters.keys():
            raise ValueError(f"{source}: human numeric and letter grades differ for {human_name}")
        for grader, score in scores.items():
            if (not isinstance(grader, str) or not grader or
                    type(score) not in (int, float) or not math.isfinite(score) or
                    not 0 <= score <= 100 or not isinstance(letters[grader], str) or not letters[grader]):
                raise ValueError(f"{source}: invalid human grade for {human_name}, grader {grader}")
        scores_by_criterion[name] = scores
        human_letters[name] = letters

    grader_ids = sorted({grader for scores in scores_by_criterion.values() for grader in scores})
    human_grades = []
    incomplete_graders = False
    for grader in grader_ids:
        grader_criteria = {}
        for name, machine_criterion in criteria.items():
            scores = scores_by_criterion[name]
            if grader not in scores:
                continue
            numeric = scores[grader]
            weight = machine_criterion["weight"]
            grader_criteria[name] = {
                "numeric_grade": numeric,
                "letter_grade": human_letters[name][grader],
                "weight": weight,
                "weighted_numeric_grade": numeric * weight,
            }
        complete = len(grader_criteria) == len(criteria)
        total = sum(item["weighted_numeric_grade"] for item in grader_criteria.values()) if complete else "NA"
        final_grade = {
            "criteria": grader_criteria,
            "numeric_grade": total,
            "letter_grade": get_letter_grade(total) if complete else "NA",
        }
        if not complete:
            final_grade.update({"incomplete": True, "reason": "missing criteria"})
            incomplete_graders = True
        human_grades.append({grader: {"final_grade": final_grade}})

    reason = "missing human grades" if not grader_ids else "missing criteria"
    human_criteria = {}
    error_criteria = {}
    for name, machine_criterion in criteria.items():
        scores = scores_by_criterion[name]
        weight = machine_criterion["weight"]
        if not scores:
            human_criteria[name] = {
                "numeric_grade": "NA", "letter_grade": "NA", "weight": weight,
                "weighted_numeric_grade": "NA", "incomplete": True, "reason": reason,
            }
            error_criteria[name] = {"error": "NA", "incomplete": True, "reason": reason}
            continue
        numeric = sum(scores.values()) / len(scores)
        human_criteria[name] = {
            "numeric_grade": numeric,
            "letter_grade": get_letter_grade(numeric),
            "weight": weight,
            "weighted_numeric_grade": numeric * weight,
        }
        error_criteria[name] = {"error": abs(machine_criterion["numeric_grade"] - numeric)}

    complete = bool(grader_ids) and not incomplete_graders and all(scores_by_criterion.values())
    human_total = sum(item["weighted_numeric_grade"] for item in human_criteria.values()) if complete else "NA"
    average_human = {
        "criteria": human_criteria,
        "numeric_grade": human_total,
        "letter_grade": get_letter_grade(human_total) if complete else "NA",
    }
    error = {
        "criteria": error_criteria,
        "error": abs(machine_average["numeric_grade"] - human_total) if complete else "NA",
    }
    if not complete:
        average_human.update({"incomplete": True, "reason": reason})
        error.update({"incomplete": True, "reason": reason})
    return human_grades, average_human, error


def run_c3(submission_id, endpoint_values, data_directory):
    if not re.fullmatch(r"[A-Za-z0-9._ -]+", submission_id) or submission_id in (".", ".."):
        raise ValueError("Invalid submission ID")
    endpoints = parse_endpoints(endpoint_values)
    if not endpoints:
        raise ValueError("At least one port:model is required")
    data_directory = Path(data_directory)
    grades = []
    machine_grades = []
    for port, model, directory in endpoints:
        source = data_directory / directory / f"{submission_id}.json"
        with source.open(encoding="utf-8") as stream:
            submission = json.load(stream)
        grade = submission.get("final_grade") if isinstance(submission, dict) else None
        validate_final_grade(grade, source)
        if grades:
            reference = grades[0]["criteria"]
            if grade["criteria"].keys() != reference.keys():
                raise ValueError(f"{source}: criteria do not match the other grades")
            for name in reference:
                if not math.isclose(grade["criteria"][name]["weight"], reference[name]["weight"],
                                    rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError(f"{source}: weight differs for criterion {name}")
        grades.append(grade)
        machine_grades.append({f"{port}:{model}": {"final_grade": grade}})

    criteria = {}
    for name, first in grades[0]["criteria"].items():
        numeric = sum(grade["criteria"][name]["numeric_grade"] for grade in grades) / len(grades)
        weighted = sum(grade["criteria"][name]["weighted_numeric_grade"] for grade in grades) / len(grades)
        criteria[name] = {
            "numeric_grade": numeric,
            "letter_grade": get_letter_grade(numeric),
            "weight": first["weight"],
            "weighted_numeric_grade": weighted,
        }
    numeric = sum(grade["numeric_grade"] for grade in grades) / len(grades)
    machine_average = {
        "criteria": criteria,
        "numeric_grade": numeric,
        "letter_grade": get_letter_grade(numeric),
    }
    human_grades, human_average, error = human_grade_results(
        submission_id, data_directory, machine_average
    )
    result = {
        "submissionid": submission_id,
        "machine_grades": machine_grades,
        "average_machine_grade": machine_average,
        "human_grades": human_grades,
        "average_human_grade": human_average,
        "error": error,
    }
    output = data_directory / "grade_submission_c3" / f"{submission_id}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    write_result(output, result)
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", help="Submission ID")
    parser.add_argument("endpoints", nargs="+", metavar="PORT:MODEL")
    args = parser.parse_args(argv)
    try:
        output = run_c3(args.submission, args.endpoints, ROOT / "data")
    except (OSError, ValueError) as error:
        print(f"[ERROR] C3 grading failed: {error}", file=sys.stderr)
        return 1
    print(f"C3 grading result: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
