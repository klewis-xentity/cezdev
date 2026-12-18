#----------------------------------------------------------------------------------------------------
# file: grade_submission.py
# desc: designed to utilize an llm to grade a students submission
# Ollama responses are streamed and assembled before grading.
# usage: python .\src\grade_submission.py grade_submission C:/Users/klewi/Desktop/cautograder/data/assignment_3/submissions/0 C:/Users/klewi/Desktop/cautograder/data/rubric_questions.txt C:/Users/klewi/Desktop/cautograder/data/assignment_3/template_code
#----------------------------------------------------------------------------------------------------
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", message=".*LangChain.*")

import os
import json
import sys
import time
import traceback
import linecache
import tempfile
from contextlib import nullcontext
from urllib.parse import urljoin
from c3dclasses.csystem.cai.cllm.cllm import CLLM
from c3dclasses.ccore.cutility.cutility import readJSONFromFilename, split_text_into_chunks, writeJSONToFilename, writeTextToFilename, readTextFromFilename, compile, test
from difflib import SequenceMatcher

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from compute_final_grade import calculate_grade_summary

try:
    import fire
except ImportError:
    fire = None

def print_question_answer_alignment(questions, answers):
    print("    -> Question/answer alignment (by position, not verified semantic matches):")
    if not isinstance(answers, list):
        print("      [INVALID] LLM output is not a JSON array; no answers can be paired")
        for index in range(1, len(questions) + 1):
            print(f"      Q{index}==>[MISSING]")
        return

    for index in range(len(questions)):
        if index < len(answers):
            print(f"      Q{index + 1}==>A{index + 1}")
        else:
            print(f"      Q{index + 1}==>[MISSING]")
    for index in range(len(questions), len(answers)):
        print(f"      [NO QUESTION]==>A{index + 1}")

def format_error_code_snippet(error):
    traceback_frames = traceback.extract_tb(error.__traceback__)
    if not traceback_frames:
        return []

    frame = traceback_frames[-1]
    source_lines = linecache.getlines(frame.filename)
    if not source_lines:
        return [f"  At {frame.filename}:{frame.lineno}"]

    start_line = max(1, frame.lineno - 2)
    end_line = min(len(source_lines), frame.lineno + 2)
    snippet = [f"  At {frame.filename}:{frame.lineno}"]
    for line_number in range(start_line, end_line + 1):
        marker = "  -> " if line_number == frame.lineno else "     "
        snippet.append(f"{marker}{line_number}: {source_lines[line_number - 1].rstrip()}")
    return snippet

#--------------------------------------------------------------
# name: generate_grading_prompt()
# desc: generates a grading prompt 
#--------------------------------------------------------------
def generate_grading_prompt(questions, source_code):    
    """
    Generates a grading prompt that outputs a JSON array of answers for each question.
    
    Args:
        questions (str): A string containing the questions for evaluating the source code separated by newlines.
        source_code (str): The source code to be evaluated.
        
    Returns:
        str: A formatted prompt for grading.
    """
    # Split the questions into a list
    question_list = [line.strip() for line in questions.replace('\r', '').split('\n') if line.strip()]
    numquestions = len(question_list)
    
    strexistance = "[yes/no]"
    strquality = "[excellent/good/satisfactory/poor/fail]"
    strquantity = "[all/alot/many/some/little/none]"
    
    # Construct the grading prompt
    prompt = {
        "instructions": (
            "Make sure just output the answers in JSON format below an nothing else. "
            f"For each of the following {numquestions} questions about the source code, provide your answer in the format: "
            f"{strexistance} - {strquantity} - {strquality}.\n"
            "Your answers should be in the form of a JSON array, with each answer corresponding to a specific question. "
            "For example, the output should look precisely and exactly like this:\n\n"
            "```json\n[\n\"yes - all - excellent\",\n\"yes - some - satifactory\",\n...\n\"yes - some - satifactory\"\n]\n```"
            "Should not look like this:\n\n"
            "```json\n[\n\"yes\" - \"all\" - \"excellent\",\n\"yes\" - \"some\" - \"satifactory\",\n...\n\"yes\" - \"alot\" - \"good\"\n]\n```"
            "Put output here within this ```json inside here ```:\n```json\n<output goes here>\n```\n"
        ),
        "questions": question_list,
        "source_code": source_code
    }
    return json.dumps(prompt, indent=4)
# end generate_grading_prompt()

#--------------------------------------------------------------
# name: generate_feedback_prompt()
# desc: generates a prompt for machine feedback
#--------------------------------------------------------------
def generate_feedback_prompt(questions, source_code, answers):
    question_list = [line.strip() for line in questions.replace('\r', '').split('\n') if line.strip()]
    prompt = {
        "instructions": (
            "Write concise grading feedback for this Java source code. "
            "Use the rubric questions and the model's rubric answers as evidence. "
            "Summarize the main strengths and the most important improvements. "
            "Return plain text only, with no JSON, markdown, or score table. "
            "Keep the feedback to 2-4 sentences."
        ),
        "questions": question_list,
        "rubric_answers": answers,
        "source_code": source_code
    }
    return json.dumps(prompt, indent=4)
# end generate_feedback_prompt()

def get_cloudflare_reauth_url(cllm=None):
    strurl = os.environ.get("CLOUDFLARE_REAUTH_URL", "").strip()
    if strurl:
        return strurl
    # end if

    api_base = getattr(cllm, "api_base", "").strip() if cllm else ""
    if api_base and "localhost" not in api_base and "127.0.0.1" not in api_base:
        return urljoin(api_base.rstrip("/") + "/", "cdn-cgi/access/login")
    # end if
    return ""
# end get_cloudflare_reauth_url()

def should_show_cloudflare_reauth_link(error_msg):
    error_msg = str(error_msg).lower()
    return (
        "agent could not process this request in time" in error_msg or
        "cloudflare" in error_msg or
        "authtoken" in error_msg or
        "auth token" in error_msg or
        "authentication token" in error_msg
    )
# end should_show_cloudflare_reauth_link()

def normalize_ollama_port(port="11434"):
    try:
        port_number = int(str(port).strip())
    except (TypeError, ValueError):
        raise ValueError(f"Invalid Ollama port: {port}")
    if port_number < 1 or port_number > 65535:
        raise ValueError(f"Invalid Ollama port: {port}")
    return str(port_number)
# end normalize_ollama_port()

#----------------------------------------------------------------------------------------------------
# class: CSubmissionGrader
# desc: an object designed to grade a submission
#----------------------------------------------------------------------------------------------------
def get_data_directory():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def get_test_suite_file():
    return os.path.join(get_data_directory(), "test_suite", "SimulationTestSuite.java")


def print_process_output(label, text):
    if text:
        print(f"    {label}:")
        print(text, end="" if text.endswith("\n") else "\n")


class CSubmissionGrader: 
    def __init__(self, build_directory=None):
        self.m_cllm = None      
        self.m_strmodel = "llama3.1"
        self.m_strspecfilename = ""
        self.m_strspec = ""
        self.m_strtemplatepath = ""
        self.m_strsubmissionpath = ""
        self.m_strbuilddirectory = build_directory
        self.m_configuredbuilddirectory = build_directory
        self.m_strjsonsubmissionfilename = ""
        self.m_jsonsubmission = None
        self.m_bcompliable = True
        self.m_bcomplete = True
        self.m_testresults = {}
        self.m_similarity_percentage = 0.0
        self.m_numoftemplatefiles = 0
        self.m_numofnontemplatefiles = 0
        self.m_numofsubmittedfiles = 0
        self.m_strdebug = ""
        self.m_strprogramname = os.path.basename(__file__).replace(".py", "")
        self.m_submission_start_time = None
        self.m_file_counts = None
        self.m_model_used = False
    # end __init__()

    def evaluateJavaSubmission(self):
        data_directory = get_data_directory()
        test_suite_file = get_test_suite_file()
        test_suite_directory = os.path.dirname(test_suite_file)
        build_context = (
            nullcontext(self.m_configuredbuilddirectory)
            if self.m_configuredbuilddirectory is not None
            else tempfile.TemporaryDirectory(
                prefix="llmautograder-test-",
                dir=data_directory
            )
        )
        with build_context as build_directory:
            self.m_strbuilddirectory = build_directory
            submission_results = {}
            print("  Starting compilation...", flush=True)
            compile_start = time.perf_counter()
            compilable = compile(
                self.m_strsubmissionpath,
                build_directory,
                submission_results,
                exclude_files=("SimulationTestSuite.java",)
            )
            print(f"  Compilation finished: {'PASSED' if compilable else 'FAILED'} "
                  f"({time.perf_counter() - compile_start:.1f} seconds)")
            compile_output = submission_results.get("compile", {})
            print_process_output("Compiler output", compile_output.get("stdout", ""))
            print_process_output("Compiler diagnostics", compile_output.get("stderr", ""))
            for error in submission_results.get("errors", []):
                if error not in (compile_output.get("stdout"), compile_output.get("stderr")):
                    print_process_output("Compilation error", error)

            test_results = {}
            print("  Starting testing...", flush=True)
            test_start = time.perf_counter()
            if os.path.isfile(test_suite_file):
                test(
                    test_suite_directory,
                    build_directory,
                    test_results,
                    test_class="SimulationTestSuite"
                )
            else:
                test_results["errors"] = [
                    f"SimulationTestSuite not run: source file not found: {test_suite_file}"
                ]
            if not compilable:
                test_results.setdefault("errors", []).append(
                    "Submission compilation failed; test results may reflect an incomplete build"
                )
                if "test" in test_results:
                    test_results["test"]["success"] = False

            test_output = test_results.get("test", {})
            if not os.path.isfile(test_suite_file):
                test_status = "NOT RUN"
            elif test_output.get("return_code") is None:
                test_status = "DID NOT COMPLETE"
            elif not compilable:
                test_status = "INCOMPLETE (submission compilation failed)"
            elif test_output.get("return_code") != 0 or test_output.get("failed", 0):
                test_status = "FAILED"
            elif test_output.get("pending", 0):
                test_status = "PENDING REVIEW"
            elif test_output.get("success"):
                test_status = "PASSED"
            else:
                test_status = "FAILED"
            print(f"  Testing finished: {test_status} "
                  f"({time.perf_counter() - test_start:.1f} seconds)", flush=True)
            if test_output.get("return_code") is not None:
                print(f"    Passed: {test_output.get('passed', 0)}, "
                      f"Failed: {test_output.get('failed', 0)}, "
                      f"Skipped: {test_output.get('skipped', 0)}, "
                      f"Pending: {test_output.get('pending', 0)}")
                if test_output["return_code"] != 0:
                    print(f"    Test exit code: {test_output['return_code']} (details in submission JSON)")
            test_compile_output = test_results.get("compile", {})
            print_process_output("Test compiler output", test_compile_output.get("stdout", ""))
            print_process_output("Test compiler diagnostics", test_compile_output.get("stderr", ""))
            for error in test_results.get("errors", []):
                if error not in (
                    test_output.get("errors_txt"),
                    test_compile_output.get("stdout"),
                    test_compile_output.get("stderr")
                ):
                    print_process_output("Testing error", error)

        self.m_testresults = {
            "compile": submission_results.get("compile", {}),
            "test": test_results.get("test", {}),
            "errors": (
                submission_results.get("errors", []) +
                test_results.get("errors", [])
            )
        }
        return compilable
    # end evaluateJavaSubmission()
    
    def create(self, strsubmissionpath, strspecfilename, strtemplatepath="", strmodel="llama3.1", strport="11434", output_dir=None):
        try:     
            # make some directories to store the rubic input artifacts in
            strhomepath = os.path.dirname(strspecfilename) 
            if not os.path.exists(strhomepath):
                return False
            # end if
            
            # make sure the homepath exist
            strhomepath = output_dir if output_dir else os.path.join(strhomepath, self.m_strprogramname)
            strsubmissionname = os.path.basename(strsubmissionpath)  # Get the filename with the extension
            strdirname = os.path.splitext(strsubmissionname)[0]  # Remove the extension
            strsubmissioncachepath = f"{strhomepath}"
            os.makedirs(f"{strhomepath}", exist_ok=True)
            #os.makedirs(f"{strhomepath}/{strdirname}", exist_ok=True) # this is where all the rubic artifacts will be stored
            self.m_strsubmissionpath = strsubmissionpath
            self.m_strtemplatepath = strtemplatepath
            self.m_strjsonsubmissioncachepath = strsubmissioncachepath
            self.m_strjsonsubmissionfilename = f"{self.m_strjsonsubmissioncachepath}/{strdirname}.json" 
            self.m_strspecfilename = strspecfilename    
            strport = normalize_ollama_port(strport)
            self.m_cllm = CLLM()
            self.m_cllm.api_base = f"http://localhost:{strport}/v1"
            self.m_cllm.stream = True
            self.m_strmodel = (strmodel or "llama3.1").strip() or "llama3.1"
            self.m_cllm.useOllama(self.m_strmodel)
            self.m_strspec = readTextFromFilename(self.m_strspecfilename)
            # Try to load existing submission data (may not exist on first run)
            if os.path.exists(self.m_strjsonsubmissionfilename):
                self.m_jsonsubmission = readJSONFromFilename(self.m_strjsonsubmissionfilename)
            else:
                print(f"  Note: No existing grading cache found, will create new one")
                self.m_jsonsubmission = None
            self.m_strdebug = ""
            print(f"  Submission: {os.path.basename(strsubmissionpath)}")
            print(f"  Rubric:     {os.path.basename(strspecfilename)}")
            print(f"  Template:   {os.path.basename(strtemplatepath)}")
            print(f"  Model:      {self.m_strmodel}")
            print(f"  Ollama Port: {strport}")
            print(f"  Grading JSON: {self.m_strjsonsubmissionfilename}")
            return True
        # end try
        except Exception as e:
            print(f"[ERROR] Failed to initialize grader: {e}")
            return False
        # end except 
    # end create()
    
    def grade(self):     
        self.m_submission_start_time = time.perf_counter()
        print(f"")
        print(f"Starting grading process...")
        print(f"  LLM model: {self.getLLMModelDescription()}")
        
        # Test LLM connectivity first
        print(f"  Testing LLM connection...")
        try:
            self.m_cllm.setMaxTokens(10)
            self.m_cllm.prompt("Say 'ok'")
            response = self.m_cllm.getPromptResponse()
            if response is None or len(response.strip()) == 0:
                print(f"")
                print(f"  [ERROR] LLM could not be reached - no response received")
                print(f"")
                print(f"  Please ensure:")
                print(f"    1. Ollama is installed and running")
                print(f"    2. Run 'ollama serve' to start the Ollama server")
                print(f"    3. The LLM model is available (e.g., 'ollama pull llama2')")
                self.m_submission_start_time = None
                return False
            print(f"  LLM connection: OK")
            print(f"")
        except Exception as e:
            error_msg = str(e)
            print(f"")
            print(f"  [ERROR] LLM could not be reached")
            print(f"")
            if "10061" in error_msg or "Connection refused" in error_msg or "NewConnectionError" in error_msg:
                print(f"  The Ollama server is not running.")
                print(f"")
                print(f"  To fix this:")
                print(f"    1. Open a new terminal")
                print(f"    2. Run: ollama serve")
                print(f"    3. Try grading again")
            else:
                print(f"  Details: {error_msg[:100]}..." if len(error_msg) > 100 else f"  Details: {error_msg}")
            self.printCloudflareReauthMessageIfNeeded(error_msg)
            print(f"")
            self.m_submission_start_time = None
            return False
        
        return self.gradeSubmissionSummary() 
    # end grade()

    def getLLMModelDescription(self):
        strplatform = getattr(self.m_cllm, "model_platform", "Unknown")
        strmodel = getattr(self.m_cllm, "model", "Unknown")
        return f"{strmodel} ({strplatform})"
    # end getLLMModelDescription()

    def printCloudflareReauthMessageIfNeeded(self, error_msg):
        if not should_show_cloudflare_reauth_link(error_msg):
            return
        # end if

        strurl = get_cloudflare_reauth_url(self.m_cllm)
        print(f"")
        print(f"  Cloudflare authentication may need to be refreshed.")
        if strurl:
            print(f"  Reauthenticate Cloudflare Auth token: {strurl}")
        else:
            print(f"  Set CLOUDFLARE_REAUTH_URL to the Cloudflare Access login URL for this LLM service.")
        # end if
    # end printCloudflareReauthMessageIfNeeded()

    def buildMetadataSummary(self):
        strcompilable = "yes - all - excellent" if self.m_bcompliable else "no - none - fail"
        strcomplete = "yes - all - excellent" if self.m_bcomplete else "no - none - fail"
        return {
            "compilable": self.compute_score(strcompilable),
            "complete": self.compute_score(strcomplete),
            "similarity_percentage": self.m_similarity_percentage,
            "number_template_files": self.m_numoftemplatefiles,
            "number_nontemplate_files": self.m_numofnontemplatefiles,
            "number_sumbitted_files": self.m_numofsubmittedfiles,
            "percentage_of_template_files": self.m_numoftemplatefiles / self.m_numofsubmittedfiles,
            "percentage_of_nontemplate_files": self.m_numofnontemplatefiles / self.m_numofsubmittedfiles,
            "test_results": self.m_testresults,
            "build_directory": self.m_strbuilddirectory,
        }

    def updateFinalGrade(self):
        rubric_path = os.path.join(get_data_directory(), "rubic", "markingRubric", "rubric.json")
        rubric = readJSONFromFilename(rubric_path)
        self.m_jsonsubmission["final_grade"] = calculate_grade_summary(self.m_jsonsubmission, rubric)
    
    def gradeMetaData(self, similarity_percent_per_file):   
        metadata_start_time = time.perf_counter()
        strsubmissionfiles = {f:f for f in os.listdir(self.m_strsubmissionpath) if f.endswith('.java')} 
        strtemplatefiles = {f:f for f in os.listdir(self.m_strtemplatepath) if f.endswith('.java')}
        numtemplatefiles = len(strtemplatefiles)
        numsame = 0
        numtemplatefiles = 0
        for strfile in strsubmissionfiles:
            if(strfile in strtemplatefiles):
                strcontents1 = readTextFromFilename(f"{self.m_strsubmissionpath}/{strfile}")
                strcontents2 = readTextFromFilename(f"{self.m_strtemplatepath}/{strfile}")
                similarity = SequenceMatcher(None, strcontents1, strcontents2).ratio()
                if(similarity > similarity_percent_per_file): 
                    numsame += 1
                numtemplatefiles += 1 
            # end if
        # end for
        self.m_bcompliable = self.evaluateJavaSubmission()
        self.m_numoftemplatefiles = numtemplatefiles
        self.m_numofnontemplatefiles = len(strsubmissionfiles) - numtemplatefiles
        self.m_numofsubmittedfiles = len(strsubmissionfiles)
        self.m_similarity_percentage = (numsame / numtemplatefiles)
        self.m_bcomplete = not (self.m_similarity_percentage > 0.85)
        
        if(self.m_jsonsubmission is None):
            self.m_jsonsubmission = {}
        # end if
        if not isinstance(self.m_jsonsubmission.get("metadata"), dict):
            self.m_jsonsubmission["metadata"] = {}
        # end if        
        self.m_jsonsubmission["metadata"].update(self.buildMetadataSummary())
        self.m_jsonsubmission.pop("final_grade", None)
        if self.m_jsonsubmission.get("filenames"):
            try:
                self.updateFinalGrade()
            except (OSError, ValueError, TypeError, KeyError) as error:
                print(f"  [ERROR] Could not calculate final grade: {error}")
                self.m_jsonsubmission["metadata_processing"] = {
                    "total_seconds": time.perf_counter() - metadata_start_time,
                    "model": None,
                    "configured_url": None,
                    "method": "metadata_only",
                }
                writeJSONToFilename(self.m_strjsonsubmissionfilename, self.m_jsonsubmission)
                return False
        else:
            print("  Final grade not calculated: no file scores are available.")
        self.m_jsonsubmission["metadata_processing"] = {
            "total_seconds": time.perf_counter() - metadata_start_time,
            "model": None,
            "configured_url": None,
            "method": "metadata_only",
        }
        writeJSONToFilename(self.m_strjsonsubmissionfilename, self.m_jsonsubmission)
        return True
    # end grade_similarity_percentages()
    
    def gradeSubmissionSummary(self):
        submission_start_time = (
            self.m_submission_start_time
            if self.m_submission_start_time is not None else time.perf_counter()
        )
        self.m_submission_start_time = None
        self.m_model_used = False
        if(self.m_jsonsubmission == None):
            self.m_jsonsubmission = {}
        # end if
        self.m_jsonsubmission.pop("final_grade", None)
        processing = {
            "total_seconds": None,
            "model": None,
            "configured_url": None,
            "method": "llm_grading",
            "files": {},
        }
        self.m_jsonsubmission["processing"] = processing
        
        # check if the code is compilable, or similar to template
        self.m_bcompliable = self.evaluateJavaSubmission()
        if not isinstance(self.m_jsonsubmission.get("metadata"), dict):
            self.m_jsonsubmission["metadata"] = {}
        self.m_jsonsubmission["metadata"]["build_directory"] = self.m_strbuilddirectory
        self.m_jsonsubmission["metadata"]["test_results"] = self.m_testresults
        self.m_similarity_percentage = self.computeSubmissionTemplateSimilarityPercentage(0.90)
        self.m_bcomplete = not (self.m_similarity_percentage > 0.85)
        if self.m_numofsubmittedfiles:
            self.m_jsonsubmission["metadata"].update(self.buildMetadataSummary())
        print(f"  Compilable: {'Yes' if self.m_bcompliable else 'No'}")
        print(f"  Complete:   {'Yes' if self.m_bcomplete else 'No'}")
        
        # get all the files
        strfiles = [f for f in os.listdir(self.m_strsubmissionpath)] 
        strfiles = [strfile for strfile in strfiles if strfile.endswith(".java")]
        count = len(strfiles)
        print(f"  Files found: {count}")
        print("")
        all_processed = count > 0
        for file_index, strfile in enumerate(strfiles):
            strfilepath = f"{self.m_strsubmissionpath}/{strfile}"
            file_start_time = time.perf_counter()
            self.m_file_counts = {"processed": 0, "cached": 0}
            file_succeeded = False
            try:
                if(strfile.endswith(".java")):
                    strcode = readTextFromFilename(strfilepath)
                    strquestions = self.m_strspec
                    print(f"  Processing: {strfile} ({len(strcode)} chars)")
                    file_succeeded = self.gradeSubmissionSummaryOfAFile(strfile, strcode, strquestions)
                    if not file_succeeded:
                        all_processed = False
                        print(f"    [ERROR] Could not grade {strfile}")
                    elapsed_minutes = (time.perf_counter() - file_start_time) / 60
                    print(f"    -> Done (Finished {elapsed_minutes:.1f} minutes)")
                # end if     
            # end try
            except Exception as e:
                all_processed = False
                error_msg = str(e)
                print(f"    [ERROR] Could not process {strfile}: {error_msg[:100]}..." if len(error_msg) > 100 else f"    [ERROR] Could not process {strfile}: {error_msg}")
                for snippet_line in format_error_code_snippet(e):
                    print(f"      {snippet_line}")
                self.printCloudflareReauthMessageIfNeeded(error_msg)
                if file_index + 1 < count:
                    print("")
                continue
            finally:
                counts = self.m_file_counts
                if not file_succeeded:
                    file_status = "failed"
                elif counts["processed"] and counts["cached"]:
                    file_status = "mixed"
                elif counts["cached"] and not counts["processed"]:
                    file_status = "cached"
                else:
                    file_status = "processed"
                processing["files"][strfile] = {
                    "duration_seconds": time.perf_counter() - file_start_time,
                    "status": file_status,
                    "processed_chunks": counts["processed"],
                    "cached_chunks": counts["cached"],
                }
                self.m_file_counts = None
            # end except
            if file_index + 1 < count:
                print("")
        # end for
        
        if all_processed:
            try:
                self.updateFinalGrade()
            except (OSError, ValueError, TypeError, KeyError) as error:
                print(f"  [ERROR] Could not calculate final grade: {error}")
                all_processed = False
        else:
            print("  [ERROR] Final grade not calculated: submission grading is incomplete.")
        processing["total_seconds"] = time.perf_counter() - submission_start_time
        if self.m_model_used:
            processing["model"] = self.m_strmodel
            processing["configured_url"] = self.m_cllm.api_base
        writeJSONToFilename(self.m_strjsonsubmissionfilename, self.m_jsonsubmission)
        writeTextToFilename("./debugtext.txt", self.m_strdebug)
        total_elapsed_minutes = (time.perf_counter() - submission_start_time) / 60
        if all_processed:
            print(f"\n  Submission complete (Finished {total_elapsed_minutes:.1f} minutes)")
        return all_processed
    # end gradeSubmissionSummary()

    def submissionFileAlreadyProcessed(self, strfilename):
        if(self.m_jsonsubmission and 
           "filenames" in self.m_jsonsubmission and
           strfilename in self.m_jsonsubmission["filenames"] and 
           self.m_jsonsubmission["filenames"][strfilename] is not None and
           "machine_feedback" in self.m_jsonsubmission and
           strfilename in self.m_jsonsubmission["machine_feedback"] and
           self.m_jsonsubmission["machine_feedback"][strfilename] is not None):
            print(f"    -> Skipping (already processed): {strfilename}")
            return True
        # end if
        return False
    # end submissionFileAlreadyProcessed()
    
    def gradeSubmissionSummaryOfAFile(self, strfilename, strfilecode, strquestiontoask):
        codefilesize = len(strfilecode)
        codefilesizelimit = 4500
        strquestions = [line.strip() for line in strquestiontoask.replace('\r', '').split('\n') if line.strip()]
        nquestions = len(strquestions)
        
        if(codefilesize > codefilesizelimit):
            print(f"    -> Splitting large file into chunks...")
            strtextchunks = split_text_into_chunks(strfilecode, codefilesizelimit, "}")
            for index, strtextchunk in enumerate(strtextchunks):
                print(f"    -> Processing chunk {index + 1}/{len(strtextchunks)}")
                if not self.gradeSubmissionSummaryOfAFile(f"{strfilename}.{index}", strtextchunk, strquestiontoask):
                    return False
            # end for
            return True
        # end if
        
        # check if the file already exist
        strfilename = strfilename.lower().strip().replace(" ","_")
        if(strfilename == ""):
            return False
        # end if
                
        if(self.submissionFileAlreadyProcessed(strfilename)):
            if self.m_file_counts is not None:
                self.m_file_counts["cached"] += 1
            self.m_jsonsubmission.setdefault("assessment_details", {}).setdefault(
                strfilename, {"duration_seconds": None, "model": None, "configured_url": None}
            )
            return True
        # end if 
        assessment_start_time = time.perf_counter()
        
        reprompt_attempt = 3
        jsonmetadatasummary = {}
        strcompilable = "yes - all - excellent" if(self.m_bcompliable) else "no - none - fail"
        strcomplete = "yes - all - excellent" if(self.m_bcomplete) else "no - none - fail"
        
        jsonmetadatasummary["compilable"] = self.compute_score(strcompilable)
        jsonmetadatasummary["complete"] = self.compute_score(strcomplete)
        jsonmetadatasummary["similarity_percentage"] = self.m_similarity_percentage
        jsonmetadatasummary["number_template_files"] = self.m_numoftemplatefiles
        
        jsonmetadatasummary["number_nontemplate_files"] = self.m_numofnontemplatefiles 
        jsonmetadatasummary["number_sumbitted_files"] = self.m_numofsubmittedfiles     
        
        jsonmetadatasummary["percentage_of_template_files"] =  self.m_numoftemplatefiles / self.m_numofsubmittedfiles     
        jsonmetadatasummary["percentage_of_nontemplate_files"] =  self.m_numofnontemplatefiles / self.m_numofsubmittedfiles     
        jsonmetadatasummary["test_results"] = self.m_testresults
        jsonmetadatasummary["build_directory"] = self.m_strbuilddirectory
        self.m_strdebug += f"compilable: {strcompilable}\n"
        self.m_strdebug += f"complete: {strcomplete}\n"
        
        try:
            strprompt = generate_grading_prompt(strquestiontoask, strfilecode)
        except Exception as e:
            print(f"    [ERROR] Could not generate prompt: {e}")
        
        print(f"    -> Sending to LLM...")
        self.m_model_used = True
        self.m_cllm.setMaxTokens(1000)
        self.m_cllm.prompt(strprompt)
        strresponse = self.m_cllm.getPromptResponse()
                     
        jsondata = self.m_cllm.parseJSON()
        print_question_answer_alignment(strquestions, jsondata)
        while (not isinstance(jsondata, list) or len(jsondata) < nquestions) and reprompt_attempt > 0: 
            returned_count = len(jsondata) if isinstance(jsondata, list) else "no JSON array"
            print(f"    -> Retrying... ({reprompt_attempt} attempts remaining; received {returned_count}, expected {nquestions})")
            self.m_cllm.setMaxTokens(1000)
            strnewprompt = (
                f"\nReturn exactly {nquestions} answers in a JSON array with no extra elements, "
                f"preamble, or explanation. The previous output had {returned_count}. "
                f"Each array element must correspond to one rubric question in order.\n\n"
                f"{strprompt}\n\nPrevious response:\n\n{strresponse}"
            )
            self.m_cllm.prompt(strnewprompt)
            strresponse = self.m_cllm.getPromptResponse()
            jsondata = self.m_cllm.parseJSON()
            print_question_answer_alignment(strquestions, jsondata)
            reprompt_attempt -= 1
        # end while

        if not isinstance(jsondata, list):
            raise ValueError(f"LLM output is not a JSON array (expected {nquestions} answers)")
        if len(jsondata) != nquestions:
            if len(jsondata) > nquestions:
                print(f"    -> Warning: LLM returned {len(jsondata)} answers; using the first {nquestions} and discarding {len(jsondata) - nquestions} trailing answer(s)")
                jsondata = jsondata[:nquestions]
            else:
                raise ValueError(f"LLM returned {len(jsondata)} answers but the rubric has {nquestions} questions")
    
        jsonfilesummary = []
        strfeedback = ""
        self.m_strdebug += f"{strfilename}\n"
        i=0
        for answer in jsondata:
            jsonfilesummary.append(self.compute_score(answer, strtoken="-")) 
            strquestion = strquestions[i] 
            self.m_strdebug += f"{answer} - {strquestion}\n"
            i += 1
        # end for
        self.m_strdebug += f"\n\n"

        try:
            print(f"    -> Generating machine feedback...")
            self.m_cllm.setMaxTokens(350)
            self.m_cllm.prompt(generate_feedback_prompt(strquestiontoask, strfilecode, jsondata))
            strfeedback = self.m_cllm.getPromptResponse().strip()
        except Exception as e:
            print(f"    [WARNING] Could not generate machine feedback: {e}")
            strfeedback = ""
        # end try
              
        if(self.m_jsonsubmission is None):
            self.m_jsonsubmission = {}
        # end if
        if("filenames" not in self.m_jsonsubmission):
            self.m_jsonsubmission["filenames"] = {}
        # end if
        if("machine_feedback" not in self.m_jsonsubmission):
            self.m_jsonsubmission["machine_feedback"] = {}
        # end if
        if("metadata" not in self.m_jsonsubmission):
            self.m_jsonsubmission["metadata"] = {}
        # end if
        
        # store the submission scores
        self.m_jsonsubmission["filenames"][strfilename] = jsonfilesummary if (jsondata) else None        
        self.m_jsonsubmission["machine_feedback"][strfilename] = strfeedback if (jsondata) else None
        if jsondata:
            self.m_jsonsubmission["metadata"].update(jsonmetadatasummary)
        else:
            self.m_jsonsubmission["metadata"] = None
        self.m_jsonsubmission.setdefault("assessment_details", {})[strfilename] = {
            "duration_seconds": time.perf_counter() - assessment_start_time,
            "model": self.m_strmodel,
            "configured_url": self.m_cllm.api_base,
        }
        if self.m_file_counts is not None:
            self.m_file_counts["processed"] += 1
        writeJSONToFilename(self.m_strjsonsubmissionfilename, self.m_jsonsubmission)
        return True
    # end gradeSubmissionSummaryOfAFile()

    def compute_score(self, strinfo, strtoken="-"):
        word2score = {
            # Existence
            "yes": 1.0,
            "no": 0.0,
            # Quantity
            "all": 1.0,
            "alot": 0.79,
            "some": 0.59,
            "little":0.49,
            "none": 0.39,
            # Quality
            "excellent": 1.0,
            "good": 0.79,
            "satisfactory": 0.59,
            "poor": 0.10,
        }

        # Split the input string and map scores
        factors = [factor.strip() for factor in strinfo.split(strtoken)]        
        if factors[0] not in word2score:
            factors[0] = "yes"
        if factors[1] not in word2score:
            factors[1] = "some"
        if factors[2] not in word2score:
            factors[2] = "satisfactory"
        
        existance = word2score.get(factors[0], 0.0) 
        quantity = word2score.get(factors[1], 0.0)
        quality = word2score.get(factors[2], 0.0)

        # Calculate weighted score
        weight = 0.5  # Quality and quantity have equal importance
        score = (existance * quantity * weight) + (existance * quality * weight)
        return score        
    # end compute_score()

    def computeSubmissionTemplateSimilarityPercentage(self, similarity_percent_per_file):
        strsubmissionfiles = {f:f for f in os.listdir(self.m_strsubmissionpath) if f.endswith('.java')} 
        strtemplatefiles = {f:f for f in os.listdir(self.m_strtemplatepath) if f.endswith('.java')}
        numtemplatefiles = len(strtemplatefiles)
        numsame = 0
        numtemplatefiles = 0
        for strfile in strsubmissionfiles:
            if(strfile in strtemplatefiles):
                strcontents1 = readTextFromFilename(f"{self.m_strsubmissionpath}/{strfile}")
                strcontents2 = readTextFromFilename(f"{self.m_strtemplatepath}/{strfile}")
                similarity = SequenceMatcher(None, strcontents1, strcontents2).ratio()
                if(similarity > similarity_percent_per_file): 
                    numsame += 1
                numtemplatefiles += 1 
            # end if
        # end for
        
        self.m_numoftemplatefiles = numtemplatefiles
        self.m_numofnontemplatefiles = len(strsubmissionfiles) - numtemplatefiles
        self.m_numofsubmittedfiles = len(strsubmissionfiles)
      
        # percentage of diferent files
        percentage_diff_in_template_files = (numsame / numtemplatefiles)
        return (percentage_diff_in_template_files)   
    # end     
    
    def isSubmissionTheSameAsTemplate(self, similarity_percent_per_file, num_of_files_percentage):
        strsubmissionfiles = {f:f for f in os.listdir(self.m_strsubmissionpath) if f.endswith('.java')} 
        strtemplatefiles = {f:f for f in os.listdir(self.m_strtemplatepath) if f.endswith('.java')}
        numtemplatefiles = len(strtemplatefiles)
        numsame = 0
        for strfile in strsubmissionfiles:
            if(strfile in strtemplatefiles):
                strcontents1 = readTextFromFilename(f"{self.m_strsubmissionpath}/{strfile}")
                strcontents2 = readTextFromFilename(f"{self.m_strtemplatepath}/{strfile}")
                similarity = SequenceMatcher(None, strcontents1, strcontents2).ratio()
                if(similarity > similarity_percent_per_file): 
                    numsame += 1        
            # end if
        # end for
        bisSubmissionTheSameAsTemplate = (numsame / numtemplatefiles) >= num_of_files_percentage
        return bisSubmissionTheSameAsTemplate
    # end isSubmissionTheSameAsTemplate()
# end CSubmissionGrader

#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# name: grade_submission()
# desc: grade summaries for a submission file
# usage: python.exe .\CSubmissionGrader\CSubmissionGrader.py grade submissionspath specification.txt templatecodepath
#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def grade_submission(strsubmissionpath, strspecfilename, strtemplatecodepath, strmodel="llama3.1", port="11434", output_dir=None):
    try:
        strport = normalize_ollama_port(port)
    except ValueError as e:
        print(f"[ERROR] {e}")
        raise SystemExit(1)
    with tempfile.TemporaryDirectory(
        prefix="llmautograder-test-", dir=get_data_directory()
    ) as build_directory:
        print(f"  Submission path: {strsubmissionpath}")
        print(f"  Rubric path:     {strspecfilename}")
        print(f"  Template path:   {strtemplatecodepath}")
        print(f"  Build path:      {build_directory}")
        print(f"  Test suite path: {get_test_suite_file()}")
        print(f"  Model:           {strmodel}")
        print(f"  Ollama port:     {strport}")
        print(f"")
        css = CSubmissionGrader(build_directory)
        create_args = (strsubmissionpath, strspecfilename, strtemplatecodepath, strmodel, strport)
        if output_dir:
            create_args += (output_dir,)
        if css.create(*create_args):
            success = css.grade()
            if success:
                print(f"")
                print(f"[OK] Grading completed successfully")
            # Error already displayed in grade()
        else:
            print(f"")
            print(f"  [ERROR] Failed to initialize grader")
            print(f"")
            print(f"  Check that these paths exist:")
            print(f"    - Submission: {strsubmissionpath}")
            print(f"    - Rubric:     {strspecfilename}")
            print(f"    - Template:   {strtemplatecodepath}")
            print(f"")
# end grade_submission()

#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
# name: grade_submission_meta_data()
# desc: grade summaries for a submission file
# usage: python.exe .\CSubmissionGrader\CSubmissionGrader.py grade submissionspath specification.txt templatecodepath
#----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def grade_submission_meta_data(strsubmissionpath, strspecfilename, strtemplatecodepath, strmodel="llama3.1", port="11434", output_dir=None):
    try:
        strport = normalize_ollama_port(port)
    except ValueError as e:
        print(f"[ERROR] {e}")
        raise SystemExit(1)
    with tempfile.TemporaryDirectory(
        prefix="llmautograder-test-", dir=get_data_directory()
    ) as build_directory:
        print(f"  Submission path: {strsubmissionpath}")
        print(f"  Rubric path:     {strspecfilename}")
        print(f"  Template path:   {strtemplatecodepath}")
        print(f"  Build path:      {build_directory}")
        print(f"  Test suite path: {get_test_suite_file()}")
        print(f"  Model:           {strmodel}")
        print(f"  Ollama port:     {strport}")
        print(f"")
        css = CSubmissionGrader(build_directory)
        create_args = (strsubmissionpath, strspecfilename, strtemplatecodepath, strmodel, strport)
        if output_dir:
            create_args += (output_dir,)
        if css.create(*create_args):
            if css.gradeMetaData(0.90):
                print(f"")
                print(f"[OK] Meta data grading completed successfully")
        else:
            print(f"")
            print(f"  [ERROR] Failed to initialize grader")
            print(f"")
            print(f"  Check that these paths exist:")
            print(f"    - Submission: {strsubmissionpath}")
            print(f"    - Rubric:     {strspecfilename}")
            print(f"    - Template:   {strtemplatecodepath}")
            print(f"")
# end grade_submission_meta_data()

#----------------------------------------
# main entry point
#----------------------------------------
if __name__ == "__main__":
    if fire is not None:
        fire.Fire()
    else:
        commands = {
            "grade_submission": grade_submission,
            "grade_submission_meta_data": grade_submission_meta_data,
        }
        if len(sys.argv) < 2 or sys.argv[1] not in commands:
            print(
                "Usage: grade_submission.py "
                "<grade_submission|grade_submission_meta_data> "
                "<submission_path> <rubric_path> <template_code_path> [model] [port] [output_dir]"
            )
            sys.exit(1)
        commands[sys.argv[1]](*sys.argv[2:])
# end if
