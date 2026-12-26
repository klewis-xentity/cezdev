# Grade Analysis Tool

This Python script, `analyze_grades.py`, is designed to analyze grading data from an autograder system. It offers functionalities to visualize grade distributions, as well as compute and display rank correlations between different grading metrics. This tool can be used to identify grading inconsistencies and validate the grading process.

## Description

The script uses the following primary functions:

- **Histograms of Grades**: Plots histograms for each grade metric to visualize the distribution of grades.
- **Rank Correlation Analysis**: Computes rank correlations (Spearman and Kendall's tau) between different grading metrics to analyze the consistency and reliability of the grading data.
- **Visualization**: Generates plots for both histograms and correlation matrices, saving them to specified file paths.

## Process Workflow Diagram

The following diagram illustrates the workflow of the analyze_grades.py script, detailing the sequence of operations from data input to output generation:

```text
+------------------+       +------------------+       +----------------------+
|                  |       |                  |       |                      |
|  Input CSV File  +------>+  Python Script   +------>+  Histogram Plots     |
| (grades.csv)     |       | (analyze_grades) |       |  & Correlation Plots |
|                  |       |                  |       |                      |
+------------------+       +---------+--------+       +-----------+----------+
                                    |                             |
                                    |                             |
                                    v                             v
                           +--------+---------+       +-----------+-----------+
                           |                  |       |                       |
                           |  Output PDFs for |       |  Output PDFs for      |
                           |  Histograms      |       |  Rank Correlations    |
                           |                  |       |                       |
                           +------------------+       +-----------------------+
```

## Dependencies

- Python 3.x
- pandas
- matplotlib
- scipy

## Installation

Ensure you have Python installed on your system. You can then install the required packages using pip:

```bash
pip install pandas matplotlib scipy
```

## Usage

To use the script, you need to provide a CSV file containing the grades and specify the prefix for output filenames of the histograms and correlation plots. Here is the general syntax to run the script:

```bash
python analyze_grades.py <grade_csv_file> <histogram_output_prefix> <correlation_output_prefix>
```

### Example

```bash
python analyze_grades.py ./data/grades.csv ./data/grades_distribution ./data/grades_rank_correlation
```

This command will read grades from `./data/grades.csv`, save histogram plots with filenames starting with `./data/grades_distribution`, and save rank correlation analysis plots with filenames starting with `./data/grades_rank_correlation`.

### Java submission builds

The submission grader prints its temporary build path at startup and records it as `metadata.build_directory` in the submission JSON. The build directory is removed when grading finishes.

The grader prints the path to `data/test_suite/SimulationTestSuite.java`, runs it, and saves its standard output, standard error, and parsed results under `metadata.test_results`. If submission compilation fails, results may reflect an incomplete build. Pending manual rubric items are reported separately from failed tests.
Compilation and testing progress and summaries are also printed to the console; detailed test output remains in the submission JSON.

After successful grading, `data\grade_submission\<submission_id>.json` contains `final_grade`: each criterion's numeric grade, letter grade, weight, and weighted numeric contribution, followed by the overall weighted numeric and letter grades. These use `data\rubic\markingRubric\rubric.json` and the existing final-grade calculation. Incomplete grading does not produce a final grade. Running `compute_final_grade.py` also updates this field in its input submission file.

To put grading JSON and its cache in another directory, place `--output-dir` immediately after the submission ID or IDs filename:

```bat
bin\grade_submission.bat 1 --output-dir "C:\grading results"
bin\grade_submissions.bat ids.txt --output-dir "C:\grading results" meta 11435 llama3.1
```

The directory is created if needed, and contains `<submission_id>.json` for each submission. Relative paths are resolved from the current directory. The shell wrappers accept the same option. C2 still reads its default assessment directory.

On Windows, launch multiple independent model evaluations in separate windows:

```bat
bin\grade_submission_by_port_model.bat 1 11434:qwen2.5:32b 11435:llama3.1
```

Each port/model uses its own cache and results under `data\grade_submission_<port>_<model>\<submission_id>.json`; characters such as `:` and `/` in model names become `_` in directory names. Conflicting directory names are rejected. The launcher reports window creation, not grading completion; check each window for errors.

After all evaluations complete, average their final grades:

```bat
python src\grade_submission_c3.py 1 11434:qwen2.5:32b 11435:llama3.1
bin\grade_submission_c3.bat 1 11434:qwen2.5:32b 11435:llama3.1
```

The result is `data\grade_submission_c3\1.json`. `machine_grades` contains one object per `port:model`, preserving its original `final_grade`; `average_machine_grade` contains arithmetic averages and letters calculated from the averaged numeric grades. Missing or invalid grades and mismatched criteria or weights are errors. This command reads completed results; it does not start grading.

Human grades come from `data\grades.json`, matched by submission ID and grader ID. Human `correctness` corresponds to machine `program_correctness`. Each criterion error is the absolute difference between the machine average and the average of available human scores; overall error is the absolute difference between the weighted overall averages. Individual human criterion letters are preserved; computed overall and average letters use the machine grading scale. Missing human grades or criteria are marked `incomplete` with a reason and `NA` for unavailable overall grades and errors.

The submission JSON also records `processing.total_seconds` and per-file durations in seconds, with file statuses indicating new or cached work. `assessment_details` records the model, configured URL, and assessment duration for each newly graded file or chunk; cached legacy results with unknown details use null values. The configured URL is the requested endpoint and may differ from an Ollama fallback address. The total includes the connection check, compilation, testing, and grading, but excludes initialization and final file writes.

### C2 assessment

Run `python src\grade_submission_c2.py 1` from the project directory. C2 reads `data\grade_submission\1.json`, the corresponding Java submission, the existing rubric questions and weighted marking rubric, and the test results recorded in the initial assessment. It does not call the LLM or rerun student code. The result is `data\grade_submission_c2\1.json`; per-submission input, verification, decision, and result histories are appended as JSONL files in the same directory.

To run C2 using the wrappers from the project directory:

```bat
bin\grade_submission_c2.bat 1
bin\grade_submissions_c2.bat ids.txt
bin\grade_submission_c2.bat 1 --test-weights "path\to\weights.json"
bin\grade_submissions_c2.bat ids.txt --test-weights "path\to\weights.json"
```

In a POSIX shell, use:

```sh
sh bin/grade_submission_c2.sh 1
sh bin/grade_submissions_c2.sh ids.txt
sh bin/grade_submission_c2.sh 1 --test-weights "path/to/weights.json"
sh bin/grade_submissions_c2.sh ids.txt --test-weights "path/to/weights.json"
```

The batch wrappers read the list from `data\submission_ids\ids.txt`, with one numeric submission ID per line. Blank lines and lines beginning with `#` are ignored. They report a summary and return a nonzero exit code if any submission fails.

The C2 result includes `final_grade` in the same format as the initial assessment, using the final C2 decisions for each criterion and the combined grade.

Its `processing` records total C2 verification time and per-file source-hashing durations in seconds. C2 does not call an LLM, so its model and configured URL are null; any recorded initial model details are copied to `initial_assessment_details`. C2 total time excludes the final result writes.

The existing rubric's aggregation rules determine the initial criterion scores. Free-text feedback is retained but marked inconclusive. Legacy assessments and test results do not contain source, rubric, question, or test-suite hashes, so their provenance is explicitly unverified and their scores are retained with unresolved flags. Matching hashes do not authenticate evidence.

Optional `--test-weights <file.json>` supplies explicit mappings, for example `{"program_correctness": {"T01": 12.5, "T02": 12.5}}`. The test weights for each mapped criterion must sum to its rubric weight times 100. Deterministic rescoring requires complete, unambiguous pass/fail results and matching `metadata.provenance` and `metadata.test_results.provenance` records containing `submission_id`, `source_hash`, `rubric_hash`, `questions_hash`, and `test_suite_hash`. The current hashes appear in the C2 result; they cannot establish when a legacy assessment was made.

### C4 interactive review

Run `python src\grade_submission_c4.py 1 11434:qwen2.5:32b` from the project directory, with the local Ollama server running. The arguments are the submission number and `PORT:MODEL`. C4 asks the model each question in `data\rubric_questions.txt` for each top-level Java file in the submission. It displays the answer, reasons, source excerpts, and the list and count of instances; review whether the existence judgment and quantity are correct, then whether each instance supports the answer. Respond with `y` or `n`. A warning marks excerpts that do not exactly match the file; all model claims still require human review.

On Windows, the same command is available through `bin\grade_submission_c4.bat 1 11434:qwen2.5:32b`.

Completed reviews and Boolean responses are saved after each question in `data\grade_submission_c4\<submission_id>.json`, separate from C3 grades. Restart the same command to resume an interrupted review. C4 rejects existing reviews if the source, rubric questions, model, or port changed; move the old result aside before starting a new review. An interruption during a question discards only that question's unfinished responses.

For each answer and instance, C4 displays and saves the 1-based starting line of an exact evidence excerpt in `line_number`. If the excerpt is absent or occurs on multiple lines, `line_number` is null; `matching_line_numbers` lists all possible starting lines. Existing reviews gain these fields when resumed, after the source and other inputs are verified.

## Files

- `analyze_grades.py`: Main script file.
- `grades.csv`: Example CSV file containing the grades data (not included in this package).

## Contributing

Contributions to this project are welcome. Please fork the repository, make your changes, and submit a pull request.

## License

This project is open-sourced under the MIT License. See the LICENSE file for more details.
