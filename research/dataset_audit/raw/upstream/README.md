---
license: mit
task_categories:
  - text-classification 
language:
  - en
tags:
  - education
  - code-grading
  - automated-assessment
  - rubric-based-grading
pretty_name: CodeGraderBench
---

## Dataset Description

This dataset contains programming assignment submissions from the cs101 course of college X, along with rubric-based human ratings. It is designed to support research in **automated code grading**, **rubric-based assessment**, and **educational AI**.

Each entry in the dataset represents a student's code submission evaluated against a specific grading criterion, along with detailed rating descriptions and a ground truth label assigned by a human evaluator.

---

## Dataset Fields

| Field | Type | Description |
|---|---|---|
| `Question` | `string` | The full programming question/problem statement given to the student. |
| `criterion` | `string` | The specific grading criterion being evaluated for this entry (e.g., "Declaration of variables"). Each question contains multiple criteria. |
| `No of Ratings` | `int` | The number of rating levels defined for this criterion (e.g., 3 means ratings A, B, and C are used). |
| `Rating A` | `string` | Description of what constitutes a top-score (Rating A) response for this criterion. |
| `Rating B` | `string` | Description of a 2nd lavel rating. (Rating B). |
| `Rating C` | `string` | Description of a 3rd lavel rating, if applicable. `0` indicates this level is not used for the criterion.|
| `Rating D` | `string` | Description of the lowest rating level (Rating D), if applicable. `0` indicates this level is not used for the criterion. |
| `Submission` | `string` | The raw student code submission, stored as a string (with `\n` for newlines). |
| `Ground Truth` | `string` | The human-assigned grade label (`A`, `B`, `C`, or `D`) for this submission on this criterion. This is the target label for supervised learning. |

---

## Example Entry

```
Question    : In the IIT Bombay hostel allocation system, students need to...
criterion   : Declaration of variables
No of Ratings: 3
Rating A    : Correctly declares the two variables as char a...
Rating B    : Some issue
Rating C    : Major issue
Rating D    : 0 (not used)
Submission  : #include<simplecpp>\nmain_program{\n    char g...
Ground Truth: A
```

---

## Source

The submissions are from programming assignments at college X, evaluated using structured rubrics. The grading criteria span multiple dimensions of code quality including variable declaration, logic correctness, edge case handling, and question specific criterion.

---

## License

This dataset is released under the **MIT License**.

```
MIT License

Copyright (c) 2026 CodeGraderBenchTeam

Permission is hereby granted, free of charge, to any person obtaining a copy
of this dataset and associated documentation files, to deal in the dataset
without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the
dataset, and to permit persons to whom the dataset is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the dataset.

THE DATASET IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE DATASET OR THE USE OR OTHER DEALINGS IN THE
DATASET.
```

---

## Citation

If you use this dataset in your research, please cite it as:

```
  @dataset{CodeGraderBench,
    title     = {CodeGraderBench: evaluating  LLMs on rubric-based grading of beginner level source code},
    year      = {2026},
    license   = {MIT},
    note      = {Available on Hugging Face Datasets}
  }
```
---

## Contributions

Contributions, corrections, and extensions to this dataset are welcome. Please open an issue or pull request on the dataset repository.