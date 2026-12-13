#--------------------------------------------------------------------
# name: cutility.py
# desc: contains functions used throughout the generation framework
#--------------------------------------------------------------------
import re
import subprocess
import glob
import os
import logging
import json
import csv
import io
import tempfile
import shutil

#--------------------------------------------------------
# initializes a global logger for the application
#--------------------------------------------------------

# constants
BIN_PATH = "./bin"

# Setup logger
logger = logging.getLogger('CUtility')
logger.setLevel(logging.DEBUG)  # Set logging level (adjust as needed)

# Create file handler
fh = logging.FileHandler('cutility.log')
fh.setLevel(logging.DEBUG)

# Create console handler for debug level
ch = logging.StreamHandler()
ch.setLevel(logging.DEBUG)

# Create formatter and add it to the handlers
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
fh.setFormatter(formatter)
ch.setFormatter(formatter)

# Add handlers to logger
logger.addHandler(fh)
logger.addHandler(ch)

#---------------------------------------------------
# name: helper functions
#---------------------------------------------------       

#--------------------------------------------------------------------
# name: listFilesInDirectory()
# desc: list all the file of a given regex in a directory
#--------------------------------------------------------------------
def listFilesInDirectory(directory, strregex):
    files = glob.glob(os.path.join(directory, strregex))
    #logger.debug(f"Files matching {strregex} in {directory}: {files}")
    return files
# end listFilesInDirectory()

#----------------------------------------------------
# name: is_pdf_file()
# desc: returns true if the filepath is a pdf file
#---------------------------------------------------- 
def is_pdf_file(file_path):
    result = file_path.lower().endswith('.pdf')
    #logger.debug(f"is_pdf_file({file_path}) -> {result}")
    return result
# is_pdf_file()

#--------------------------------------------------------------------
# name: writeTextFromFilename()
# desc: write text to a file
#--------------------------------------------------------------------
def writeTextToFilename(strfilename, strtext, strmode='w'):
    try:
        with open(strfilename, strmode) as outfile:
            outfile.write(strtext)
        #logger.info(f"Text successfully written to {strfilename}")
    except Exception as e:
        logger.error(f"Error writing to {strfilename}: {e}")
    # end with()
# end writeTextToFilename()

#--------------------------------------------------------------------
# name: readTextFromFilename()
# desc: reads text from a file
#--------------------------------------------------------------------
def readTextFromFilename(strfilename):
    try:
        with open(strfilename, "r") as infile:
            data = infile.read()
        #logger.info(f"Text successfully read from {strfilename}")
        return data
    except Exception as e:
        logger.error(f"Error reading from {strfilename}: {e}")
        return None
    # end with()
# end readTextFromFilename()

#--------------------------------------------------------------------
# name: readTextFromPDFFilename()
# desc: reads text from a pdffile
#--------------------------------------------------------------------
def readTextFromPDFFilename(strpdffilename):
    strtext = ""
    try:
        from PyPDF2 import PdfReader

        with open(strpdffilename, "rb") as infile:   
            pdf_reader = PdfReader(infile)
            for page in pdf_reader.pages:
                strtext += page.extract_text()
        logger.info(f"Text extracted from PDF: {strpdffilename}")
    except ModuleNotFoundError as e:
        if e.name == "PyPDF2":
            logger.error("PyPDF2 is required to read PDF files. Install it with: python -m pip install PyPDF2")
        else:
            logger.error(f"Error reading PDF {strpdffilename}: {e}")
    except Exception as e:
        logger.error(f"Error reading PDF {strpdffilename}: {e}")
    return strtext
# end readTextFromPDFFilename()

#--------------------------------------------------------------------
# name: readJSONFromFilename()
# desc: reads json from a filename
#--------------------------------------------------------------------
def readJSONFromFilename(strjsonfilename):
    # Open the JSON file for reading
    with open(strjsonfilename, 'r') as file:
        # Load the contents of the file into a Python dictionary
        return json.load(file)
    return None
# end readJSONFromFilename()

#--------------------------------------------------------------------
# name: writeJSONToFilename()
# desc: writes json to a filename
#--------------------------------------------------------------------
def writeJSONToFilename(strjsonfilename, data):    
    # Write the dictionary to a JSON file
    with open(strjsonfilename, 'w') as file:
        json.dump(data, file, indent=4)  # indent=4 is for p
# end writeJSONToFilename()

#---------------------------------------------------------------------------------------------------
# name: readTextFromFilenameEx()
# desc: reads text from a file containing placeholder variable and filename that point to content
#----------------------------------------------------------------------------------------------------
def readTextFromFilenameEx(strfilename, varlist=None):
    #logger.debug(f"Reading and processing file: {strfilename}")
    content = replaceFilenameReferencesWithContents(readTextFromFilename(strfilename), varlist)
    #logger.debug(f"Processed content from {strfilename}: {content[:100]}...")  # Log first 100 characters
    return content
# end readTextFromFilenameEx()

#---------------------------------------------------------------------------------------------------
# name: extractTextFromFilename()
# desc: returns a code snippet embedded in text
#----------------------------------------------------------------------------------------------------
def extractTextFromFilename(strfilename):
    if(is_pdf_file(strfilename)):
        #logger.debug(f"Extracting text from PDF: {strfilename}")
        return readTextFromPDFFilename(strfilename)
    #logger.debug(f"Extracting text from regular file: {strfilename}")
    return readTextFromFilenameEx(strfilename)
# end extractTextFromFilename()

#--------------------------------------------------------------------
# name: getFilenameReferencesFromText()
# desc: returns filename references (placeholders) found in text
#--------------------------------------------------------------------
def getFilenameReferencesFromText(strText):
    pattern = r'<filename:(.*?)>'
    matches = re.findall(pattern, strText)
    #logger.debug(f"Filename references extracted from text: {matches}")
    return matches
# end getFilenameReferencesFromText()

#--------------------------------------------------------------------
# name: replaceFilenameReferencesWithContents()
# desc: replace placeholder varibles with content from a filename
#--------------------------------------------------------------------
def replaceFilenameReferencesWithContents(strText, varlist=None):
    #logger.debug(f"Replacing filename references in text.")
    strfilenames = getFilenameReferencesFromText(strText)
    for strfilename in strfilenames:
        strFileContents = extractTextFromFilename(strfilename)
        #logger.debug(f"Replacing <filename:{strfilename}> with its contents.")
        strText = strText.replace(f"<filename:{strfilename}>", strFileContents)
        # replace the variables
        if varlist:
            #logger.debug(f"Replacing variable references in text.")
            for varname in varlist:
                varvalue = varlist[varname]
                #logger.debug(f"Replacing <varname:{varname}> with {varvalue}")
                strText = strText.replace(f"<varname:{varname}>", f"{varvalue}")
            # end for
        # end if
    # end for    
    #logger.debug(f"Final replaced text: {strText[:100]}...")  # Log first 100 characters of final text
    return strText
# end replaceFilenameReferencesWithContents()

#---------------------------------------------------------------------------------------------------
# name: extractFilenameFromText()
# desc: same as readTextFromFilenameEx()
#----------------------------------------------------------------------------------------------------
def extractFilenameFromText(strText):
    repattern = r'\b\w+\.py\b'
    match = re.search(repattern, strText)
    result = match.group() if match else None
    #logger.debug(f"extractFilenameFromText({strText[:100]}...) -> {result}")  # Log first 100 characters of input
    return result
# end extractFilenameFromText()

#---------------------------------------------------------------------------------------------------
# name: extractCodeSnippetFromText()
# desc: returns a code snippet embedded in text
#----------------------------------------------------------------------------------------------------
def extractCodeSnippetFromText(strText):
    code_pattern = r'```(.*?)```'  # Regex pattern to match code blocks
    code_matches = re.findall(code_pattern, strText, re.DOTALL)
    #logger.debug(f"Code snippets extracted: {code_matches}")
    return [code_block.strip() for code_block in code_matches]
# end extractCodeSnippetFromText()

#---------------------------------------------------------------------------------------------------
# name: executeCodeFromFilename()
# desc: executes code stored in a filename
#----------------------------------------------------------------------------------------------------
def executeCodeFromFilename(strfilename):
    try:
        result = subprocess.run(['python', strfilename], capture_output=True, text=True)
        logger.info(f"Executed {strfilename}: Return code {result.returncode}")
        #logger.debug(f"Args: {result.args}, Stdout: {result.stdout[:100]}..., Stderr: {result.stderr[:100]}...")  # Log first 100 characters
        return result
    except Exception as e:
        logger.error(f"Error executing {strfilename}: {e}")
        return None
# end executeCodeFromFilename()

#-------------------------------------------------------------------------------------------------------
# name: split_text()
# desc: splites a large body of text due to llm limitation
#-------------------------------------------------------------------------------------------------------
def split_text(text, max_chars=8000):
    if(text == ""):
        return "" 
    chunks = []
    while len(text) > max_chars:
        split_index = text[:max_chars].rfind(". ") + 1  # Split at the nearest sentence end
        if split_index == 0:  # Fallback if no sentence boundary found
            split_index = max_chars
        chunks.append(text[:split_index].strip())
        text = text[split_index:].strip()
    chunks.append(text)
    return chunks
# end split_text()


#----------------------------------------------------------------------
# name: is_compilable()
# desc: determines if the javafiles in a given path are compilable
#----------------------------------------------------------------------
def _set_results_json_object(results_json_object, results):
    if isinstance(results_json_object, dict):
        results_json_object.clear()
        results_json_object.update(results)
    elif isinstance(results_json_object, (str, os.PathLike)):
        writeJSONToFilename(os.fspath(results_json_object), results)


def _compile_java(source_files, build_dir, results, working_directory):
    command = ["javac", "-d", build_dir, *source_files]
    results["compile"]["command"] = " ".join(command)
    compile_result = subprocess.run(
        command,
        cwd=working_directory,
        capture_output=True,
        text=True,
        timeout=300
    )
    results["compile"]["return_code"] = compile_result.returncode
    results["compile"]["stdout"] = compile_result.stdout
    results["compile"]["stderr"] = compile_result.stderr
    results["compile"]["success"] = compile_result.returncode == 0
    return compile_result


def _empty_build_directory(srcdirectory, outdirectory):
    srcdirectory = os.path.abspath(srcdirectory)
    outdirectory = os.path.abspath(outdirectory)
    if os.path.dirname(outdirectory) == outdirectory:
        raise ValueError(f"Refusing to empty filesystem root: {outdirectory}")
    if os.path.normcase(srcdirectory) == os.path.normcase(outdirectory):
        raise ValueError(
            "Compilation output directory cannot be the source directory"
        )

    os.makedirs(outdirectory, exist_ok=True)
    for entry in os.scandir(outdirectory):
        if entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path)
        else:
            os.unlink(entry.path)
    return outdirectory


def compile(srcdirectory, outdirectory, resultsJSON, exclude_files=()) -> bool:
    results = {
        "compile": {
            "command": "",
            "success": False,
            "return_code": None,
            "stdout": "",
            "stderr": "",
            "build_directory": ""
        },
        "errors": []
    }

    try:
        srcdirectory = os.path.abspath(srcdirectory)
        outdirectory = os.path.abspath(outdirectory)
        excluded_names = {os.path.normcase(name) for name in exclude_files}
        source_files = sorted(
            path for path in glob.glob(os.path.join(srcdirectory, "*.java"))
            if os.path.normcase(os.path.basename(path)) not in excluded_names
        )
        if not source_files:
            results["errors"].append(
                f"No Java source files found in {srcdirectory}"
            )
            _set_results_json_object(resultsJSON, results)
            return False

        outdirectory = _empty_build_directory(srcdirectory, outdirectory)
        results["compile"]["build_directory"] = outdirectory
        compile_result = _compile_java(
            source_files, outdirectory, results, srcdirectory
        )
        if compile_result.returncode != 0 and compile_result.stderr:
            results["errors"].append(compile_result.stderr)
        _set_results_json_object(resultsJSON, results)
        return compile_result.returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        results["errors"].append(str(e))
        _set_results_json_object(resultsJSON, results)
        return False
# end compile()


def test(strsrcdir, stroutdir, resultsJSON, test_class=None):
    results = {
        "compile": {
            "command": "",
            "success": False,
            "return_code": None,
            "stdout": "",
            "stderr": "",
            "build_directory": ""
        },
        "test": {
            "command": "",
            "success": False,
            "return_code": None,
            "results_csv": "",
            "errors_txt": "",
            "cases": [],
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "pending": 0
        },
        "errors": []
    }

    try:
        strsrcdir = os.path.abspath(strsrcdir)
        stroutdir = os.path.abspath(stroutdir)
        test_sources = sorted(
            glob.glob(os.path.join(strsrcdir, "*.java"))
        )
        if not test_sources:
            results["errors"].append(
                f"No Java test source files found in {strsrcdir}"
            )
            _set_results_json_object(resultsJSON, results)
            return results
        if not os.path.isdir(stroutdir):
            results["errors"].append(
                f"Compiled output directory not found: {stroutdir}"
            )
            _set_results_json_object(resultsJSON, results)
            return results

        command = [
            "javac",
            "-cp",
            stroutdir,
            "-d",
            stroutdir,
            *test_sources
        ]
        results["compile"]["command"] = " ".join(command)
        results["compile"]["build_directory"] = stroutdir
        compile_result = subprocess.run(
            command,
            cwd=strsrcdir,
            capture_output=True,
            text=True,
            timeout=300
        )
        results["compile"]["return_code"] = compile_result.returncode
        results["compile"]["stdout"] = compile_result.stdout
        results["compile"]["stderr"] = compile_result.stderr
        results["compile"]["success"] = compile_result.returncode == 0
        if compile_result.returncode != 0:
            if compile_result.stderr:
                results["errors"].append(compile_result.stderr)
            _set_results_json_object(resultsJSON, results)
            return results

        classes = []
        for source_file in test_sources:
            with open(source_file, "r", encoding="utf-8") as infile:
                source = infile.read()
            if not re.search(r"\bstatic\s+void\s+main\s*\(", source):
                continue
            package_match = re.search(
                r"^\s*package\s+([\w.]+)\s*;", source, re.MULTILINE
            )
            class_name = os.path.splitext(os.path.basename(source_file))[0]
            classes.append(
                f"{package_match.group(1)}.{class_name}"
                if package_match else class_name
            )

        if test_class is not None:
            classes = [class_name for class_name in classes if class_name == test_class]
            if not classes:
                results["errors"].append(
                    f"Java test entry point not found: {test_class} in {strsrcdir}"
                )
                _set_results_json_object(resultsJSON, results)
                return results

        if not classes:
            results["errors"].append(
                f"No Java test entry point found in {strsrcdir}"
            )
            _set_results_json_object(resultsJSON, results)
            return results

        results["test"]["results_csv"] = ""
        results["test"]["errors_txt"] = ""
        commands = []
        return_codes = []
        cases = []
        for class_name in classes:
            command = ["java", "-cp", stroutdir, class_name]
            commands.append(" ".join(command))
            test_result = subprocess.run(
                command,
                cwd=strsrcdir,
                capture_output=True,
                text=True,
                timeout=300
            )
            return_codes.append(test_result.returncode)
            if test_result.stdout:
                results["test"]["results_csv"] += test_result.stdout
                cases.extend(list(csv.DictReader(io.StringIO(test_result.stdout))))
            if test_result.stderr:
                results["test"]["errors_txt"] += test_result.stderr
                if test_result.returncode != 0:
                    results["errors"].append(test_result.stderr)

        results["test"]["command"] = "; ".join(commands)
        results["test"]["return_code"] = (
            max(return_codes) if return_codes else None
        )
        results["test"]["cases"] = cases
        results["test"]["passed"] = sum(
            row.get("status", "").lower() == "pass" for row in cases
        )
        results["test"]["skipped"] = sum(
            row.get("status", "").lower() == "skip" for row in cases
        )
        results["test"]["pending"] = sum(
            row.get("status", "").lower() == "pending" for row in cases
        )
        results["test"]["failed"] = (
            len(cases) - results["test"]["passed"] -
            results["test"]["skipped"] - results["test"]["pending"]
        )
        results["test"]["success"] = (
            all(return_code == 0 for return_code in return_codes) and
            bool(cases) and
            results["test"]["failed"] == 0 and
            results["test"]["pending"] == 0
        )
        _set_results_json_object(resultsJSON, results)
        return results
    except (OSError, subprocess.SubprocessError) as e:
        results["errors"].append(str(e))
        _set_results_json_object(resultsJSON, results)
        return results
# end test()


def is_compilable(
    directory,
    results_json_object=None,
    additional_source_files=None,
    build_directory=None
):
    if not additional_source_files and build_directory:
        return compile(directory, build_directory, results_json_object)

    results = {
        "compile": {
            "command": "",
            "success": False,
            "return_code": None,
            "stdout": "",
            "stderr": "",
            "build_directory": ""
        },
        "errors": []
    }

    try:
        source_files = sorted(glob.glob(os.path.join(directory, "*.java")))
        excluded_sources = {
            os.path.basename(os.path.abspath(source_file))
            for source_file in additional_source_files or []
        }
        source_files = [
            source_file
            for source_file in source_files
            if os.path.basename(source_file) not in excluded_sources
        ]
        source_files.extend(
            os.path.abspath(source_file)
            for source_file in additional_source_files or []
        )
        if not source_files:
            results["errors"].append(f"No Java source files found in {directory}")
            _set_results_json_object(results_json_object, results)
            return False

        if build_directory:
            build_directory = os.path.abspath(build_directory)
            os.makedirs(build_directory, exist_ok=True)
            results["compile"]["build_directory"] = build_directory
            compile_result = _compile_java(
                source_files, build_directory, results, directory
            )
        else:
            with tempfile.TemporaryDirectory(
                prefix="llmautograder-compile-"
            ) as build_directory:
                results["compile"]["build_directory"] = build_directory
                compile_result = _compile_java(
                    source_files, build_directory, results, directory
                )

        success = compile_result.returncode == 0
        if not success and compile_result.stderr:
            results["errors"].append(compile_result.stderr)
        _set_results_json_object(results_json_object, results)
        return success
    except (OSError, subprocess.SubprocessError) as e:
        results["errors"].append(str(e))
        _set_results_json_object(results_json_object, results)
        return False
# end is_compilable()


#----------------------------------------------------------------------
# name: is_testable()
# desc: runs an already-compiled test suite class
#----------------------------------------------------------------------
def is_testable(sutdir_java, testsuite_java, results_json_object=None):
    results = results_json_object if isinstance(results_json_object, dict) else {}
    if "compile" not in results:
        results["compile"] = {}
    if "errors" not in results:
        results["errors"] = []
    results["test"] = {
            "command": "",
            "success": False,
            "return_code": None,
            "results_csv": "",
            "errors_txt": "",
            "cases": [],
            "passed": 0,
            "failed": 0
        }

    try:
        testsuite_java = os.path.abspath(testsuite_java)
        if not os.path.isfile(testsuite_java):
            results["errors"].append(f"Test suite not found: {testsuite_java}")
            return False

        build_directory = results["compile"].get("build_directory")
        if not build_directory or not os.path.isdir(build_directory):
            results["errors"].append(
                "Test suite has not been compiled; call is_compilable first"
            )
            return False

        testsuite_class = os.path.splitext(
            os.path.basename(testsuite_java)
        )[0]
        command = ["java", "-cp", build_directory, testsuite_class]
        results["test"]["command"] = " ".join(command)
        test_result = subprocess.run(
            command,
            cwd=sutdir_java,
            capture_output=True,
            text=True,
            timeout=300
        )

        results["test"]["return_code"] = test_result.returncode
        results["test"]["results_csv"] = test_result.stdout
        results["test"]["errors_txt"] = test_result.stderr
        rows = list(csv.DictReader(io.StringIO(test_result.stdout)))
        results["test"]["cases"] = rows
        results["test"]["passed"] = sum(
            row.get("status", "").lower() == "pass" for row in rows
        )
        results["test"]["failed"] = len(rows) - results["test"]["passed"]
        results["test"]["success"] = (
            test_result.returncode == 0 and
            bool(rows) and
            results["test"]["failed"] == 0
        )
        if not results["test"]["success"] and test_result.stderr:
            results["errors"].append(test_result.stderr)
        return results["test"]["success"]
    except (OSError, subprocess.SubprocessError) as e:
        results["errors"].append(str(e))
        return False
# end is_testable()


def split_text_into_chunks(text, chunk_size, splitbychar="."):
    """
    Splits a given text into manageable chunks based on the specified chunk size and split character.
    
    Args:
        text (str): The text to split.
        chunk_size (int): The maximum size of each chunk.
        splitbychar (str): The character to prioritize for splitting. Default is '}'.
    
    Returns:
        list: A list of text chunks.
    """
    chunks = []
    while len(text) > chunk_size:
        # Find the best split point based on the split character within the chunk size
        split_point = text[:chunk_size].rfind(splitbychar)
        
        if split_point == -1:  # If the split character is not found, split at the last sentence
            split_point = text[:chunk_size].rfind(". ")
            if split_point == -1:  # If no sentence ending found, force split at chunk size
                split_point = chunk_size
        
        chunks.append(text[:split_point + 1].strip())
        text = text[split_point + 1:].strip()
    
    if text:  # Add any remaining text
        chunks.append(text)
    
    return chunks
# end split_text_into_chunks()

def print_block(strprefix, strsuffix, datatoprint, strlinechar="-"):
    print(f"{strprefix}-begin-{strsuffix}{strlinechar*50}")
    print(f"{datatoprint}")
    print(f"{strprefix}-end-{strsuffix}{strlinechar*50}")
# end print_block()
