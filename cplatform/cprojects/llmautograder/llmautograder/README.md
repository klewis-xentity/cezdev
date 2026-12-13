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

### C2 assessment

Run `python src\grade_submission_c2.py 1` from the project directory. C2 reads `data\grade_submission\1.json`, the corresponding Java submission, the existing rubric questions and weighted marking rubric, and the test results recorded in the initial assessment. It does not call the LLM or rerun student code. The result is `data\grade_submission_c2\1.json`; per-submission input, verification, decision, and result histories are appended as JSONL files in the same directory.

The existing rubric's aggregation rules determine the initial criterion scores. Free-text feedback is retained but marked inconclusive. Legacy assessments and test results do not contain source, rubric, question, or test-suite hashes, so their provenance is explicitly unverified and their scores are retained with unresolved flags. Matching hashes do not authenticate evidence.

Optional `--test-weights <file.json>` supplies explicit mappings, for example `{"program_correctness": {"T01": 12.5, "T02": 12.5}}`. The test weights for each mapped criterion must sum to its rubric weight times 100. Deterministic rescoring requires complete, unambiguous pass/fail results and matching `metadata.provenance` and `metadata.test_results.provenance` records containing `submission_id`, `source_hash`, `rubric_hash`, `questions_hash`, and `test_suite_hash`. The current hashes appear in the C2 result; they cannot establish when a legacy assessment was made.

## Files

- `analyze_grades.py`: Main script file.
- `grades.csv`: Example CSV file containing the grades data (not included in this package).

## Contributing

Contributions to this project are welcome. Please fork the repository, make your changes, and submit a pull request.

## License

This project is open-sourced under the MIT License. See the LICENSE file for more details.
