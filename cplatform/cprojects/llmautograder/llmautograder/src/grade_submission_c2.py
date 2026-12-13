"""Verify an existing submission assessment against recorded evidence."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "c3dclassessdk_py"))
from compute_final_grade import calculate_grade_summary, get_letter_grade


def read_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def submission_hash(directory, file_timings=None):
    sources = sorted(directory.glob("*.java"), key=lambda path: path.name)
    if not sources:
        raise ValueError(f"No Java source files found in {directory}")
    digest = hashlib.sha256()
    for path in sources:
        start_time = time.perf_counter()
        name = path.name.encode("utf-8")
        content = path.read_bytes()
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
        if file_timings is not None:
            file_timings[path.name] = {
                "duration_seconds": time.perf_counter() - start_time,
                "operation": "source_hash",
            }
    return digest.hexdigest()


def validate_inputs(assessment, rubric, questions):
    if not isinstance(assessment, dict) or not isinstance(rubric, dict) or not rubric:
        raise ValueError("Assessment and rubric must be nonempty JSON objects")
    metadata = assessment.get("metadata")
    scores = assessment.get("filenames")
    feedback = assessment.get("machine_feedback")
    if not isinstance(metadata, dict) or not isinstance(scores, dict) or not scores:
        raise ValueError("Assessment requires metadata and per-file scores")
    if not isinstance(feedback, dict) or set(feedback) != set(scores):
        raise ValueError("Feedback must be present for each assessed file or chunk")
    for name, values in scores.items():
        if not isinstance(name, str) or not isinstance(values, list) or len(values) != len(questions):
            raise ValueError(f"Invalid score array for {name}")
        if not isinstance(feedback[name], str):
            raise ValueError(f"Missing feedback for {name}")
        for value in values:
            if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"Invalid score for {name}")
    for key in ("compilable", "complete", "similarity_percentage"):
        value = metadata.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"Invalid assessment metadata: {key}")
    used_questions = []
    total_weight = 0
    for name, criterion in rubric.items():
        if not isinstance(name, str) or not isinstance(criterion, dict):
            raise ValueError("Invalid rubric criterion")
        weight = criterion.get("weight")
        indices = criterion.get("questions")
        if type(weight) not in (int, float) or not math.isfinite(weight) or weight <= 0:
            raise ValueError(f"Invalid rubric weight: {name}")
        if (criterion.get("op") not in ("or", "majority") or
                not isinstance(indices, list) or not indices or
                any(type(index) is not int or not 0 <= index < len(questions) for index in indices)):
            raise ValueError(f"Invalid rubric questions or aggregation: {name}")
        used_questions.extend(indices)
        total_weight += weight
    if sorted(used_questions) != list(range(len(questions))) or not math.isclose(total_weight, 1.0):
        raise ValueError("Rubric must cover each question once and weights must sum to 1")
    claims = assessment.get("claims", [])
    if not isinstance(claims, list):
        raise ValueError("Claims must be an array")
    seen = set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("Invalid claim")
        criterion_id, claim_id = claim.get("criterion_id"), claim.get("claim_id")
        refs = claim.get("evidence_refs")
        if (not isinstance(criterion_id, str) or criterion_id not in rubric or
                not isinstance(claim_id, str) or not claim_id or
                (criterion_id, claim_id) in seen or
                not isinstance(claim.get("text"), str) or
                not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs)):
            raise ValueError("Invalid or duplicate claim")
        seen.add((criterion_id, claim_id))


def validate_provenance(record, expected, label):
    if record is None:
        return False
    if not isinstance(record, dict):
        raise ValueError(f"Invalid {label} provenance")
    for key, value in expected.items():
        if key in record and record[key] != value:
            raise ValueError(f"{label} provenance mismatch: {key}")
    return all(value is not None and record.get(key) == value for key, value in expected.items())


def validate_test_weights(test_weights, rubric):
    if not isinstance(test_weights, dict):
        raise ValueError("Test weights must be an object keyed by criterion")
    for criterion_id, weights in test_weights.items():
        if criterion_id not in rubric or not isinstance(weights, dict) or not weights:
            raise ValueError(f"Invalid test weights for {criterion_id}")
        if any(not isinstance(test_id, str) or not test_id or
               type(weight) not in (int, float) or not math.isfinite(weight) or weight <= 0
               for test_id, weight in weights.items()):
            raise ValueError(f"Invalid test weight in {criterion_id}")
        maximum = rubric[criterion_id]["weight"] * 100
        if not math.isclose(sum(weights.values()), maximum, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"Test weights for {criterion_id} must sum to {maximum}")


def collect_evidence(assessment):
    metadata = assessment["metadata"]
    test_results = metadata.get("test_results")
    if test_results is None:
        return [], None, ["Initial assessment does not contain test results"]
    if not isinstance(test_results, dict):
        raise ValueError("Invalid test results")
    test = test_results.get("test", {})
    if not isinstance(test, dict):
        raise ValueError("Invalid test result data")
    cases = test.get("cases", [])
    if not isinstance(cases, list):
        raise ValueError("Invalid test cases")
    evidence = []
    for index, case in enumerate(cases):
        if (not isinstance(case, dict) or not isinstance(case.get("test_id"), str) or
                not case["test_id"] or not isinstance(case.get("status"), str)):
            raise ValueError(f"Invalid test case at index {index}")
        evidence.append({
            "evidence_id": f"test-{index + 1}",
            "test_id": case["test_id"],
            "status": case["status"].lower(),
        })
    errors = test_results.get("errors", [])
    if not isinstance(errors, list) or not all(isinstance(error, str) for error in errors):
        raise ValueError("Invalid test errors")
    return evidence, test_results, errors


def verify_criterion(criterion_id, original_score, weights, evidence, trustworthy, has_feedback, claims):
    selected = [item for item in evidence if item["test_id"] in weights]
    by_id = {item["evidence_id"]: item for item in selected}
    checks = []
    for claim in claims:
        refs = claim["evidence_refs"]
        status = "inconclusive"
        reason = "Free-text claim needs semantic verification"
        if not refs or any(ref not in by_id for ref in refs):
            reason = "Missing or invalid evidence reference"
        elif not trustworthy:
            reason = "Evidence provenance or test run is unverified"
        elif claim.get("kind") == "test_outcome" and len(refs) == 1:
            item = by_id[refs[0]]
            asserted = claim.get("asserted_status")
            reason = "Test claim does not match a recorded pass/fail outcome"
            if (item["test_id"] == claim.get("test_id") and
                    item["status"] in ("pass", "fail") and asserted in ("pass", "fail")):
                status = "supported" if item["status"] == asserted else "contradicted"
                reason = "Structured test claim compared with the recorded outcome"
        checks.append({
            "claim_id": claim["claim_id"], "text": claim["text"],
            "evidence_refs": refs, "status": status, "reason": reason,
        })
    score = None
    reason = "No deterministic test mapping is configured"
    if weights:
        grouped = {test_id: [item for item in selected if item["test_id"] == test_id] for test_id in weights}
        if not trustworthy:
            reason = "Assessment or test provenance is unverified, or the test run was incomplete"
        elif not all(len(items) == 1 and items[0]["status"] in ("pass", "fail") for items in grouped.values()):
            reason = "Required test outcomes are missing, ambiguous, or not pass/fail"
        else:
            score = sum(weights[test_id] for test_id, items in grouped.items() if items[0]["status"] == "pass")
            reason = "Weighted test outcomes compared with the initial score"
    score_status = (
        "inconclusive" if score is None else
        "supported" if math.isclose(score, original_score, rel_tol=1e-9, abs_tol=1e-9) else
        "contradicted"
    )
    statuses = [score_status] + [check["status"] for check in checks]
    if has_feedback:
        statuses.append("inconclusive")
    status = ("contradicted" if "contradicted" in statuses else
              "inconclusive" if "inconclusive" in statuses else "supported")
    return {
        "criterion_id": criterion_id,
        "status": status,
        "score_status": score_status,
        "verified_score": score,
        "reason": reason,
        "feedback_status": "inconclusive" if has_feedback else "not_provided",
        "feedback_reason": "Free-text feedback cannot be verified by the test-outcome verifier" if has_feedback else "",
        "claim_checks": checks,
        "evidence_refs": [item["evidence_id"] for item in selected],
        "verifier_version": "1.0",
    }


def automatic_decision(criterion_id, original, maximum, verification):
    verified = verification["verified_score"]
    if verified is not None and verification["score_status"] == "contradicted":
        final, action = verified, "deterministic_rescore"
    elif verification["status"] == "supported":
        final, action = original, "accept"
    else:
        final, action = original, "retain_with_unresolved_flag"
    return {
        "criterion_id": criterion_id,
        "max_points": maximum,
        "original_score": original,
        "final_score": final,
        "action": action,
        "verification_status": verification["status"],
        "unresolved_claims": (
            verification["feedback_status"] == "inconclusive" or
            any(check["status"] != "supported" for check in verification["claim_checks"])
        ),
        "policy_version": "1.0",
    }


def append_record(path, record):
    event = {**record, "recorded_at": datetime.now(timezone.utc).isoformat()}
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, allow_nan=False) + "\n")


def write_result(path, result):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(result, stream, indent=4, allow_nan=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def run_c2(submission_id, data_directory, test_weights=None):
    submission_start_time = time.perf_counter()
    if not isinstance(submission_id, str) or not re.fullmatch(r"[0-9]+", submission_id):
        raise ValueError("Submission ID must contain only digits")
    data_directory = Path(data_directory)
    submission_dir = data_directory / "assignment_3" / "submissions" / submission_id
    assessment_path = data_directory / "grade_submission" / f"{submission_id}.json"
    rubric_path = data_directory / "rubic" / "markingRubric" / "rubric.json"
    questions_path = data_directory / "rubric_questions.txt"
    suite_path = data_directory / "test_suite" / "SimulationTestSuite.java"
    assessment_bytes = assessment_path.read_bytes()
    rubric_bytes = rubric_path.read_bytes()
    questions_bytes = questions_path.read_bytes()
    assessment = json.loads(assessment_bytes)
    rubric = json.loads(rubric_bytes)
    questions = [line.strip() for line in questions_bytes.decode("utf-8").splitlines() if line.strip()]
    validate_inputs(assessment, rubric, questions)
    if test_weights is None:
        test_weights = {}
    validate_test_weights(test_weights, rubric)
    assessment_details = assessment.get("assessment_details", {})
    if not isinstance(assessment_details, dict):
        raise ValueError("Invalid initial assessment details")
    file_timings = {}
    context = {
        "submission_id": submission_id,
        "source_hash": submission_hash(submission_dir, file_timings),
        "rubric_hash": hashlib.sha256(rubric_bytes).hexdigest(),
        "questions_hash": hashlib.sha256(questions_bytes).hexdigest(),
        "test_suite_hash": file_hash(suite_path) if suite_path.is_file() else None,
    }
    initial_verified = validate_provenance(assessment["metadata"].get("provenance"), context, "Assessment")
    evidence, test_results, errors = collect_evidence(assessment)
    evidence_verified = validate_provenance(
        test_results.get("provenance") if test_results is not None else None,
        context, "Evidence"
    )
    test_run = test_results.get("test", {}) if test_results is not None else {}
    compile_run = test_results.get("compile", {}) if test_results is not None else {}
    test_return_code = test_run.get("return_code")
    expected_test_failure = test_return_code == 1 and any(item["status"] == "fail" for item in evidence)
    trustworthy = (
        initial_verified and evidence_verified and
        all(expected_test_failure and error == test_run.get("errors_txt") for error in errors) and
        isinstance(compile_run, dict) and compile_run.get("success") is True and
        (test_return_code == 0 or expected_test_failure)
    )
    initial_grade = calculate_grade_summary(assessment, rubric)
    decisions = []
    verifications = []
    has_feedback = any(assessment["machine_feedback"].values())
    for criterion_id, criterion in rubric.items():
        maximum = criterion["weight"] * 100
        original = initial_grade["criteria"][criterion_id]["weighted_numeric_grade"]
        verification = verify_criterion(
            criterion_id, original, test_weights.get(criterion_id, {}),
            evidence, trustworthy, has_feedback,
            [claim for claim in assessment.get("claims", []) if claim["criterion_id"] == criterion_id]
        )
        decisions.append(automatic_decision(criterion_id, original, maximum, verification))
        verifications.append(verification)
    final_criteria = {}
    for decision in decisions:
        criterion_id = decision["criterion_id"]
        initial_criterion = initial_grade["criteria"][criterion_id]
        weight = initial_criterion["weight"]
        if decision["action"] == "deterministic_rescore":
            numeric = decision["final_score"] / weight
            if numeric > 100 and math.isclose(numeric, 100, rel_tol=1e-9, abs_tol=1e-9):
                numeric = 100.0
        else:
            numeric = initial_criterion["numeric_grade"]
        final_criteria[criterion_id] = {
            "numeric_grade": numeric,
            "letter_grade": get_letter_grade(numeric),
            "weight": weight,
            "weighted_numeric_grade": decision["final_score"],
        }
    total_score = sum(decision["final_score"] for decision in decisions)
    if total_score > 100 and math.isclose(total_score, 100, rel_tol=1e-9, abs_tol=1e-9):
        total_score = 100.0
    run = {
        **context, "run_id": str(uuid.uuid4()), "condition": "C2",
        "initial_assessment_hash": hashlib.sha256(assessment_bytes).hexdigest(),
    }
    result = {
        **run,
        "provenance": {
            "assessment": "verified" if initial_verified else "unverified",
            "evidence": "verified" if evidence_verified else "unverified",
        },
        "criteria": decisions,
        "verifications": verifications,
        "evidence": evidence,
        "evidence_errors": errors,
        "initial_feedback": assessment["machine_feedback"],
        "initial_assessment_details": assessment_details,
        "initial_total_score": sum(decision["original_score"] for decision in decisions),
        "total_score": total_score,
        "final_grade": {
            "criteria": final_criteria,
            "numeric_grade": total_score,
            "letter_grade": get_letter_grade(total_score),
        },
        "max_points": sum(decision["max_points"] for decision in decisions),
        "unresolved": any(
            decision["unresolved_claims"] or decision["action"] == "retain_with_unresolved_flag"
            for decision in decisions
        ),
        "processing": {
            "total_seconds": None,
            "model": None,
            "configured_url": None,
            "method": "deterministic_verification",
            "files": file_timings,
        },
    }
    output = data_directory / "grade_submission_c2"
    output.mkdir(parents=True, exist_ok=True)
    append_record(output / f"{submission_id}.inputs.jsonl", {
        **run, "assessment": assessment, "evidence": evidence, "test_weights": test_weights,
    })
    for verification, decision in zip(verifications, decisions):
        append_record(output / f"{submission_id}.verification.jsonl", {**run, **verification})
        append_record(output / f"{submission_id}.audit.jsonl", {**run, **decision})
    result["processing"]["total_seconds"] = time.perf_counter() - submission_start_time
    append_record(output / f"{submission_id}.results.jsonl", result)
    write_result(output / f"{submission_id}.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description="Run C2 verification on an existing assessment")
    parser.add_argument("submission_id")
    parser.add_argument("--test-weights", type=Path, help="JSON file mapping criterion IDs to weighted test IDs")
    args = parser.parse_args()
    try:
        weights = read_json(args.test_weights) if args.test_weights else None
        result = run_c2(args.submission_id, ROOT / "data", weights)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"[ERROR] C2 assessment failed: {error}\n")
    print(f"C2 score: {result['total_score']:.2f}/{result['max_points']:.2f}")
    print(f"Unresolved: {'yes' if result['unresolved'] else 'no'}")
    print(f"Output: {ROOT / 'data' / 'grade_submission_c2' / (args.submission_id + '.json')}")


if __name__ == "__main__":
    main()
