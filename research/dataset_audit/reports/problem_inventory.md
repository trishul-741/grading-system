# Problem inventory and recommendations — v1.1

Status: **PROPOSED REVIEW ONLY**.
50 original exact question groups; full original text and rating definitions follow. No problems are merged.

## Ranking policy

- Gate: >=50 strict candidates and complete, single-version original rubric definitions.
- Desk-reviewed rubric/question alignment: CLEAR, REVIEW, CONTRADICTION; then question clarity HIGH, MODERATE, LOW.
- Then standard-C++ candidate fraction, observed/active criterion-label coverage, mean criterion entropy (bits), complete-coverage fraction, fewer conflicting groups, and problem SHA-256 tie-break.
- Pool size above 50 is not a ranking factor. Original categorical labels are never converted to marks.

Desk-review judgments and rationales are explicit in `problem_reviews.json`; they are assistant-authored recommendations pending human research review, not compiler checks or validated psychometric ratings.

## Top three

| Rank | Problem | Strict candidates | Criteria | Problem SHA-256 |
| --- | --- | ---: | ---: | --- |
| 1 | Reverse array and sum values above x | 152 | 6 | `541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736` |
| 2 | Reverse sequence and replace odd values | 167 | 5 | `64b8a3fb8290465629beaf9fe37e9214dc311bd36c9973710404318030f9d4d8` |
| 3 | Reverse array and identify peaks | 175 | 5 | `173c75d27daf906d6e9b57f0faf3c63846d71d9ef2926a48cd72819985dccbc5` |

## Complete inventory

### 06c32f92ea366752a442a1bf60b1e1f0269deb7e067b7954c660ef117e860a0d

**Recursive combination counting**
Strict candidates: 144; criteria: 4; complete coverage: 153; all labels valid: 153; complete descriptions: 153.

Original question:

```text
Write a C++ program to calculate the number of possible sequences that can be formed under certain conditions using recursion. The program should define a recursive function 'combination(int n, int k)' which calculates the total number of ways to arrange 'n' and 'k' such that the count follows a specific recursive relationship.

Code must fulfil these requirements:
A. Input: Accept two integers, 'n' and 'k', from the user

B. Recursive Function Definition: Define a recursive function 'int combination(int n, int k)' that follows the rules below:

C. Base Cases:
    1. If 'n == 1' and 'k >= 1', return '1'
       (Only one way to arrange if one element is available but multiple positions exist.)
    2. If 'k == 1' and 'n >= k', return 'n'
       (If there’s only one position, the number of ways equals the number of elements available.)
    3. If either 'n < 0' or 'k < 0', return '0'
       (Negative values are invalid)

D. Recursive Relation: combination(n, k) = combination(n - 1, k) + combination(n, k - 1)

E. Function Call and Output
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Base case Identification",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns 0 or 1 when n or k become 0\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Calls the funcion from the main and prints the result",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly calls the function from the main\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declarations of variable, taking input, and final output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares and reads two integers as input and cout for final output\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Implementation of the Recursive Relationship",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly implements the recursive call as defined in the hint. \n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":616}`; strict groups: `{"train":144}`.

Desk review: Question base cases use n=1/k=1 but the rubric describes zero cases; undefined zero-state behavior and encoding artifacts require resolution.

### 0b10b14c9810f3972c8f9e6cec7834d198691198fe81bdf32c54ee683efda6e0

**Babylonian square-root approximation**
Strict candidates: 156; criteria: 5; complete coverage: 179; all labels valid: 181; complete descriptions: 181.

Original question:

```text
An iterative method, called the Babylonian method, for finding square roots, was known to the ancient Babylonians (1500 BC) and Greeks (100 AD) long before Newton invented his general procedure. Here's how it works. Suppose you are given any positive number S. To find the square root of S, do the following: Make an initial guess. Guess any positive number x0.Improve the guess. Apply the formula x1 = (x0 + S / x0) / 2. The number x1 is a better approximation to sqrt(S).Iterate until convergence. Apply the formula xn+1 = (xn + S / xn) / 2 until the process converges. Convergence is achieved when the absolute difference between xn+1  and xn falls below some user specified epsilon.Your job is to write a C++ program containing a function that determines the approximate square root of the number S (taken as input) up to some desired precision epsilon. To get credit, you must write a function.

Input Format - S should be greater than 0. Epsilon should be small in value. 
Output Format - Print the value of the square root up to 5 decimal places.  

Constraints
S > 0, 
epsilon <= 0.01.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or no comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok variable names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Use of function beyond what was instructed or any other nice quality.",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing Extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Whether babylonian method is correctly implemented",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "fully correct",
        "Rating B": "Almost correct",
        "Rating C": "tried in right somewhat direction",
        "Rating D": "totally wrong"
      }
    ]
  },
  {
    "criterion": "Whether babylonian method is implemented in a function",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Separate function is used and function signature is correct",
        "Rating B": "Separate function is used but function signature is not correct",
        "Rating C": "totally wrong",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":903}`; strict groups: `{"test":156}`.

Desk review: Formula and output precision are supplied, but initial-guess choice, epsilon lower bound, and open-ended extra-quality criterion need calibration.

### 0b4b2d0061edd678f26b08d87f5f0106f2ad9eb375502ce034c5e1f3c8437166

**Problem Description**
Strict candidates: 0; criteria: 6; complete coverage: 155; all labels valid: 156; complete descriptions: 156.

Original question:

```text
Problem Description

You are building a text analyzer tool. One of its features is detecting vowel clusters in a word.

Your task is to write a program that takes a word and counts how many vowel clusters it contains.

What is a Vowel Cluster?

A vowel cluster is a group of one or more vowels (a, e, i, o, u) that appear consecutively without any consonants in between.

Examples:

- "ae" is one vowel cluster.  
- "a" is one vowel cluster.  
- "abc" has one vowel cluster: "a".  

For example, in the word "beautiful", the vowels "eau" form one vowel cluster. Later, "i" and "u" form their own clusters. Hence, the word contains 3 vowel clusters in total.

--------------------------------------------------

Input Format

- An integer n, the length of the word.  
- A word of n lowercase English letters.

--------------------------------------------------

Output Format

- Print a single integer representing the number of vowel clusters in the word.

--------------------------------------------------

Assumptions on Input

1 <= n <= 100000  

--------------------------------------------------

Note

- Do not print any extra messages such as:
  cout << "Enter a number"
  cout << "The computed answer is"
- Use cout only to print the computed final output.
- Do not print unnecessary spaces.
- Do not hard-code the result.
- If any test case passes by simply printing output without logic, marks will not be awarded.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts an integer N and N characters as input\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Cluster Check",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly keeps track of whether the character belongs to the vowel cluster or not. \n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Counter for Cluster Count",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly increments the variable that maintains the counter for vowel clusters and prints it\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variables as required\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Determining Vowel",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly determines if the character entered is a vowel or not\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly iterates the loop N times\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":950}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 0c86707ccedf31b0220e97a3f366a2ccf96cffaa78305b43a59b91fb00ceb534

**Write a C++ program that implements the Babylonian Algorithm to approximate the square root of any given posit**
Strict candidates: 2; criteria: 8; complete coverage: 160; all labels valid: 160; complete descriptions: 160.

Original question:

```text
Write a C++ program that implements the Babylonian Algorithm to approximate the square root of any given positive real number. The program should take a floating-point value as input and print the final approximation of the square root rounded to three digits after the decimal point.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Is a loop is called and able to break correctly ?",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "if loop able to break correctly by comparing the difference of previous and updated x values and epsilon correctly?",
        "Rating B": "if  a  loop is called in the code",
        "Rating C": "if no loop is identified in the code",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is x value updated correctly?",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "if x value is updated using the babylonian formula (x + input_number / x) / 2 correctly",
        "Rating B": "if x value is not correctly updated with small logical error",
        "Rating C": "if x value is not correctly updated",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "if standard libraries ( sqrt, pow) are used?",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "if no standard C++ library is used",
        "Rating B": "if any one of the standard C++ libraries was used",
        "Rating C": "if both standard C++  libraries were used",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1280}`; strict groups: `{"test":2}`.

Desk review: Not desk-reviewed: human research review needed.

### 0e25b67c22b6267fc187f2c542eb13e9f1f96f238ba591894b16ee86b879490d

**Rock-Paper-Scissors is a simple game played by two people, where the two players simultaneously gesture any on**
Strict candidates: 5; criteria: 5; complete coverage: 154; all labels valid: 154; complete descriptions: 154.

Original question:

```text
Rock-Paper-Scissors is a simple game played by two people, where the two players simultaneously gesture any one of the three objects ‘rock’, ‘paper’, or ‘scissors’. The rules are straightforward: rock beats scissors, scissors beats paper, and paper beats rock. The outcome of each round is a win for the player whose object beats that of the other player, or a tie if both players choose the same object. For example, if player 1 chooses rock and player two chooses paper, then player 2 wins as paper beats rock. 

Write a C++ program to accept two characters as input from the user. These denote the choice made by player 1 and player 2, respectively. The choices would be r for rock, p for paper, and s for scissors. Print which player wins (1 or 2, or T for tie). 

Input Format Two characters in lowercase. 

Output Format 1 or 2 or T 

Assumptions on Input Assume that the characters input by the user will be either r, p, or s.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts two characters as input",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Comparing for player 1 and 2 win",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly compares all cases of player 1 winning.",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the two variables as char",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints the output",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "comparing for tie",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly compares if both players have input same response.",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":770}`; strict groups: `{"train":5}`.

Desk review: Not desk-reviewed: human research review needed.

### 109cdf69f9e75155515eb9e7484e64a1ec201ee32e4d9e84400714f60b8ddc0a

**In this problem, you are required to write only two functions in the file implementation.cpp. A main program (**
Strict candidates: 0; criteria: 7; complete coverage: 139; all labels valid: 139; complete descriptions: 139.

Original question:

```text
In this problem, you are required to write only two functions in the file implementation.cpp. A main program (main.cpp) is already provided and must not be modified.

Function 1: noOfDays

int noOfDays(int m)

Write a function named noOfDays that takes a single integer m (1 to 12 inclusive) and returns the number of days in that month for the year 2025.

You may refer to a calendar to determine the correct number of days for each month.

Examples:

noOfDays(7) must return 31  
noOfDays(2) must return 28  

When this function is called:
- Argument m is guaranteed to be between 1 and 12.

--------------------------------------------------

Function 2: oneWeekLater

int oneWeekLater(int d, int m)

Write another function named oneWeekLater which MUST USE the function noOfDays.

This function takes two integers:
- d represents the day.
- m represents the month.

The function should return a single integer representing the day (between 1 and 31) that occurs exactly 7 days after the given day and month.

Examples:

oneWeekLater(20, 8) must return 27  
oneWeekLater(24, 2) must return 3  

Explanation:
- 27 August is 7 days after 20 August.
- 3 March is 7 days after 24 February.

When this function is called:
- Argument d is guaranteed to be between 1 and 31.
- Argument m is guaranteed to be between 1 and 12.

--------------------------------------------------

Main Program

A main program (main.cpp) is already provided. It reads the day and month from input and calls the functions noOfDays and oneWeekLater with appropriate arguments.

You must only implement the required functions in implementation.cpp.

--------------------------------------------------

Note

- Do not print any extra messages such as:
  cout << "Enter a number"
  cout << "The computed answer is"
- Use cout only to print the computed final output.
- Do not print unnecessary spaces.
- Do not hard-code the answers.
- If any test case passes by simply printing output without logic, marks will not be awarded.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Function noOfDays: Condition to check the number of days in the month",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks the condition for the number of days in the month and appropriately sets the value to be returned\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function noOfDays: Correctly returns the value",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns the value to the function from where it was called\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function noOfDays: Declaration and header",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares the function and definition i.e. correct return type along with the name of the function and its arguments\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function oneWeekLater: Calling the function noOfDays",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly calls the function noOfDays from this function to compute the number of days the month has\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function oneWeekLater: Computing the day that occurs after 7 days",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly computes the day that occurs after 7 days based on the provided day and month\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function oneWeekLater: Correctly returns the value",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns the value to the main\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function oneWeekLater: Declaration and header",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares the function and definition i.e. correct return type along with the name of the function and its arguments\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":994}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 114985745d778bd86a7c5434dbdb63aba8cd6097b89a371619478e50c5ecc5a3

**You are given an infinite alternating series:**
Strict candidates: 6; criteria: 6; complete coverage: 129; all labels valid: 130; complete descriptions: 130.

Original question:

```text
You are given an infinite alternating series:
1-1/2!+1/3!-1/4!+1/5!  ... 
Your task is to compute the sum of the first N terms of this series. The series alternates in sign, with each term involving the reciprocal of a factorial.

Example: If n = 1, the n terms of the series is just 1. Hence, answer is 1.000000

Input Format: A single positive integer N where 1 ≤ N ≤ 15.

Output Format
	A single floating-point number representing the sum of the first N terms of the series, rounded to exactly 6 decimal places. 
	To print exactly six digits after the decimal point, write std::cout << std::setprecision(6) << std::fixed << ans;. Here we assume that the answer is stored in variable ans.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accumulating sum",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly keeps accumulating the sum of the series",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Alternating signs",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly changes the sign +ve to -ve and vice versa",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Computation of factorial",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly computes factorial",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable 'n' and accepts it",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints the output",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Traversing of the loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly traverses the loop n times",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":775}`; strict groups: `{"train":6}`.

Desk review: Not desk-reviewed: human research review needed.

### 173c75d27daf906d6e9b57f0faf3c63846d71d9ef2926a48cd72819985dccbc5

**Reverse array and identify peaks**
Strict candidates: 175; criteria: 5; complete coverage: 177; all labels valid: 178; complete descriptions: 178.

Original question:

```text
Write a C++ program that accepts a dynamically sized array and performs the following operations:

Initialization: Accept an integer n denoting the array size, followed by n integer elements.

Reverse Traversal: Output the array elements in reverse sequence, space-separated, on a single line.

Peak Detection: Identify all "peak" elements within the array. A peak is strictly defined as an element that is greater than both its preceding and succeeding neighbors. Print the 0-based indices of all identified peaks on a new line, separated by spaces. If the array contains no peaks, leave the second line blank.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts n, and array/vector as input\n",
        "Rating B": "Some Issue.",
        "Rating C": "Major Issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and array/vector.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the two variables n, and array/vector\n",
        "Rating B": "Some Issue.",
        "Rating C": "Major Issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Finding the Peak element",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly writes the logic for peak element\n",
        "Rating B": "Some Issue.",
        "Rating C": "Major Issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the output\n",
        "Rating B": "Some Issue.",
        "Rating C": "Major Issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Prints array/vector in reverse\n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the array/vector in reverse order\n",
        "Rating B": "Some Issue.",
        "Rating C": "Major Issue.",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":889}`; strict groups: `{"train":175}`.

Desk review: Direct input, reverse output, strict neighboring-peak definition and focused criteria; endpoints and very small arrays require a shared interpretation; array-size bounds are not specified.

### 186da6a776fa0ed4bff1890c6a11e8afa13100bbd1be37f0a79c9e7970a5063a

**Given a real number y   [0,1], find the value of x, in radians, such that sin(x) = y, without using any trigon**
Strict candidates: 1; criteria: 6; complete coverage: 135; all labels valid: 135; complete descriptions: 135.

Original question:

```text
Given a real number y   [0,1], find the value of x, in radians, such that sin(x) = y, without using any trigonometric-inverse function. The value x should lie within the interval [0, pi(3.14) /2]. Write an iterative program that prints the value of x. Do NOT use a brute-force search at all.

Constraints

0 <= y <= 1

0 <= x <=  pi (3.14) /2
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "E.g. Use of functions beyond what was instructed or any other code quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined",
        "Rating B": "No extra things",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Implementation of binary search, gradient descent or any appropriate iterative method.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly using binary search correct query / Correct iterative update",
        "Rating B": "Slight mistake in update of binary search / iterative method",
        "Rating C": "Used linear search or completely incorrect search",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output correctness",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correct answer along with appropriate output format",
        "Rating B": "Correct answer with different method OR wrong output format",
        "Rating C": "Completely incorrect output",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of Variable Names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Name",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Termination of loops",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Appropriately terminating any loop used",
        "Rating B": "Loop goes in an infinite loop or wrong termination condition",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":810}`; strict groups: `{"test":1}`.

Desk review: Not desk-reviewed: human research review needed.

### 216d79a42a1be26c5771635beff66ca5a891129d8e050e38ee90235463832693

**In this problem, you need to check if a given finite sequence appears as a sub-sequence in the Fibonacci seque**
Strict candidates: 24; criteria: 6; complete coverage: 160; all labels valid: 160; complete descriptions: 160.

Original question:

```text
In this problem, you need to check if a given finite sequence appears as a sub-sequence in the Fibonacci sequence. A finite sequence is said to be a Fibonacci sub-sequence if it is contained in the Fibonacci sequence in the same relative order but not necessarily consecutively. 
For example, the finite sequence 2, 5, 8 is a Fibonacci sub-sequence.  But 2, 8, 5 is not. Write a C++ program to accept an integer M followed by a finite sequence of M numbers. Your task is to determine if this finite sequence is a Fibonacci sub-sequence. You should output the following:
●	true or false
○	true: if the given finite sequence is a Fibonacci sub-sequence. E.g. on inputs “3 3 8 13”  and “3 3 5 8”
○	false  otherwise
Input Format An integer M followed by M integers

Assumptions on Input
●	Assume that the integer M will be between 1 and 19, both inclusive 
●	Assume that the sub-sequence numbers will be between 0 and 5000, both inclusive
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Checking the condition for output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly Checking the condition for output to print True or False",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Computation of the fibonacci sequence",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly Computes the fibonacci sequence",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variable and taking input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable M and followed by another variable to input the subsequence",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Logic for checking the subsequence",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly writes the logic for checking the subsequence",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loop M times",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly iterates the loop M times",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints the output",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":966}`; strict groups: `{"train":24}`.

Desk review: Not desk-reviewed: human research review needed.

### 4cf40fa081e2c8c680eb8798e3713078dad32cd81ac02e63262525aac0bcb423

**Title: House Robbers**
Strict candidates: 0; criteria: 9; complete coverage: 108; all labels valid: 112; complete descriptions: 1.

Original question:

```text
Title: House Robbers

Problem Description

A robber is planning to rob houses along a street. Each house has a certain amount of money. However, the robber cannot rob two adjacent houses because doing so will trigger the alarm system.

Your task is to determine the maximum amount of money the robber can steal without robbing two adjacent houses.

You must solve this problem using recursion and/or memoization.



Your Task

1. Read an integer n representing the number of houses.
2. Read n integers into an array A[], where A[i] represents the money in the i-th house.
3. Implement a recursive function to decide at each house whether to rob it or skip it.
4. Use a base condition to stop recursion.
5. Use memoization to optimize repeated calculations.
6. Return the maximum money that can be robbed and print it.



Rules

- If you rob a house, you cannot rob the next adjacent house.
- At each index, you must decide:
  - Rob the current house and move to i+2, OR
  - Skip the current house and move to i+1.
- The answer is the maximum value obtained from these choices.



Input Format

- An integer n.
- n integers representing the money in each house.



Output Format

- Print a single integer representing the maximum money that can be robbed.


Assumptions on Input

- 1 <= n <= 10^5  
- 0 <= A[i] <= 10^9
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": null,
        "Rating B": "Some issue. ",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Base condition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly handles the base conditions and returns appropriately\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Deciding rob or not rob",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly decides whether to rob or not rob the house.",
        "Rating B": "Some issue.",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and array",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable n and array/vector\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. ",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function Definition\n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The function is correctly defined (correct return type and arguments with correct dataype). The number of arguments may vary.",
        "Rating B": "Some issue. ",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Memoization: The code may vary (used the code provided by the instructor or completely implemented by students)\n",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Correctly uses memoization by storing and retrieving results for each index and avoiding redundant recursive calls.\n",
        "Rating B": "Some issue with memoization.",
        "Rating C": "Memoization not used\n",
        "Rating D": "Major issue. \n"
      }
    ]
  },
  {
    "criterion": "Output\n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the output\n",
        "Rating B": "Some issue.",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Recursion call",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly sets up the recursive call, with valid parameters and both conditions to rob or not rob the house",
        "Rating B": "Some issue.",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Returning correct answer to main",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns the answer to main\n",
        "Rating B": "Some issue.",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1000}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 4e0f7edfaaa455b1f46e1cb8b31eb43ec58e09dfb03bff615d17ac55394afca7

**A sequence of characters ‘(‘ and ‘)’ is said to be balanced or valid, if it can be obtained from a valid mathe**
Strict candidates: 11; criteria: 5; complete coverage: 136; all labels valid: 140; complete descriptions: 140.

Original question:

```text
A sequence of characters ‘(‘ and ‘)’ is said to be balanced or valid, if it can be obtained from a valid mathematical expression by erasing all other symbols. For instance, from a mathematical expression like (1+2)*((3+4)*(1+2)) yields a balanced sequence ()(()()). On the other hand, the sequence (() or the sequence )( is not balanced. Write a C++ program to read a sequence of characters consisting of characters ‘(‘ and ‘)’ and identify if it is VALID or INVALID. To check whether a sequence is valid, it is enough to keep track of the count of ‘(‘s and ‘)’s seen at any point in the sequence, when scanning the sequence left to right. You can use a few examples to understand when a sequence becomes invalid. 
Input Format
A non-negative integer n, followed by a sequence of n characters consisting of ‘(’ and ‘)’  

Output Format
VALID N
or
INVALID N 

where N = openCount - closeCount, where openCount is the number of  ‘(’ symbols and  closeCount is the number of  ‘)’ symbols in the sequence.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Declaration of variables and accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declared and accepts input for the variable n and char for accepting paranthesis",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Final count",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly computes the count of '(' - ')",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Logic to check valid parenthesis",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly implements the logic to determine if the sequence of parentheses is valid. This includes maintaining a counter, ensuring the counter does not go negative. Student's logic could be slightly different, as long as the logic works",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loop to iterate from 1 to n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly iterates the loop to accept all the n characters",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Printing Valid and Invalid",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints VALID / INVALID and the count based on the condition",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":688}`; strict groups: `{"train":11}`.

Desk review: Not desk-reviewed: human research review needed.

### 541c615be21b3f95a9e4d6f00f4e59839cdedf2f032cf494a014bf8902ce4736

**Reverse array and sum values above x**
Strict candidates: 152; criteria: 6; complete coverage: 155; all labels valid: 157; complete descriptions: 157.

Original question:

```text
Write a C++ program that performs the following operations:
1. Input:
   Accept an integer 'n' representing the size of an array.
   Accept 'n' integer elements and store them in the array.
   Accept another integer 'x'.

2. Reverse Printing:
   Print the array elements in reverse order separated by spaces

3. Sum Calculation:
   Calculate and display the sum of all elements greater than 'x'

### Input Format
n
A1 A2 A3 ... An
x

### Output Format
First line: elements of the array in reverse order
Second line: sum of all elements greater than 'x'

### Constraints
'1 ≤ n ≤ 1000'
'-10^6 ≤ A[i], x ≤ 10^6'
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts n, x, and array/vector as input\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Calculating sum",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly keeps accumulating the sum if greater than x\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and array",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the two variables n, x, and array/vector\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the output\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Prints array/vector in reverse",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the array/vector in reverse order\n",
        "Rating B": "Some issue. ",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Traversing of the loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly traverses the loop n times\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":939}`; strict groups: `{"train":152}`.

Desk review: Explicit bounded inputs and two output lines; threshold comparison and reverse traversal align with six focused criteria. No discretionary bonus/penalty criteria. Generic B/C descriptions still need evaluator calibration.

### 55cb5d5f5bc7f042147a8f5fc09e7b62a83bcb530871b18870fd8a925868ab7b

**Write a C++ program to convert a binary number (that may contain a fractional part) into its corresponding dec**
Strict candidates: 0; criteria: 11; complete coverage: 70; all labels valid: 70; complete descriptions: 70.

Original question:

```text
Write a C++ program to convert a binary number (that may contain a fractional part) into its corresponding decimal value. The program should take two binary values as input, one representing the number before the radix point and the other representing the number after the radix point. The program should convert the binary values into their corresponding decimal values and print the resulting value rounded to two decimal places. The program should use functions to convert the integer and fractional binary parts into integer and double values, respectively, and add the integer and double values to obtain the final decimal value. The program should use the cout statement to print the resulting value with two digits after the decimal point.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "calculation of final decimal number in main function by adding outputs from two functions",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "if integer and fractional parts are called in main function and added to give correct decimal number",
        "Rating B": "if integer and fractional parts are called in main function but final answer is wrong",
        "Rating C": "if addition of integer and fractional part is not done",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is a seperate function called for binary fractional part ?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if a seperate function is called and returned the value to main function",
        "Rating B": "if seperate function is not called or directly written in main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is a seperate function called for binary integer part ?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if a seperate function is called and returned the value to main function",
        "Rating B": "if seperate function is not called or directly written in main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is each digit of binary representation is correctly extracted",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if each digit is correctly extracted using modulo 10",
        "Rating B": "if each digit is not correctly extracted",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is each digit of fractional part of binary representation is correctly extracted",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if each digit is correctly extracted using modulo 10",
        "Rating B": "if each digit is not correctly extracted",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is the decimal number correctly calculated?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if extracted digits are multiplied with negative powers of two to get correct decimal number",
        "Rating B": "if multiplication of digit with powers of two was wrongly done",
        "Rating C": "0",
        "Rating D": "0"
      },
      {
        "No of Ratings": 2,
        "Rating A": "if extracted digits are multiplied with powers of two to get correct decimal number",
        "Rating B": "if multiplication of digit with powers of two was wrongly done",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":852}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 5de0256d51a3e8fabc91f8a08e1a6d1142e916ff24133d7efd5abe99bdc3d5c3

**Write a program to accept an integer n and print an n x n square grid filled with alternating concentric L-sha**
Strict candidates: 0; criteria: 6; complete coverage: 168; all labels valid: 170; complete descriptions: 170.

Original question:

```text
Write a program to accept an integer n and print an n x n square grid filled with alternating concentric L-shaped patterns using the characters 'o' and 'x'.

The pattern always starts with the character 'o'.

The next row and column are filled with 'x', forming an L shape flipped on the vertical axis.

Then again with 'o', alternating until the entire grid is filled.

Examples

Input:
4

Output:
oxox
xxox
ooox
xxxx

Input:
7

Output:
oxoxoxo
xxoxoxo
oooxoxo
xxxxoxo
oooooxo
xxxxxxo
ooooooo


Input Format

An integer n.


Output Format

Print the n x n pattern of concentric L shapes using 'o' and 'x'.


Note

- Do not print any extra messages such as:
  cout << "Enter a number"
  cout << "The computed answer is"
- Use cout only to print the computed final output.
- Do not print unnecessary spaces.
- Do not hard-code the output.
- If any test case passes by simply printing with cout and without logic, marks will not be awarded.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts an integer as input\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable(s) as required\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loops through the number of columns",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly iterates over the loop for the number of columns",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loops through the number of rows",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly iterates over the loop for the number of rows\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Printing the 'o' or 'x' in the pattern",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Correctly determines whether to print 'o' or 'x' and prints it\n",
        "Rating B": "Some minor issues like computing whether the row is even or odd, determining the next character, etc\n",
        "Rating C": "Some issue. \n",
        "Rating D": "Major issue. \n"
      }
    ]
  },
  {
    "criterion": "Space and New line",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints new line chracter for printing the pattern on n lines\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1014}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 64b8a3fb8290465629beaf9fe37e9214dc311bd36c9973710404318030f9d4d8

**Reverse sequence and replace odd values**
Strict candidates: 167; criteria: 5; complete coverage: 171; all labels valid: 173; complete descriptions: 173.

Original question:

```text
You are given a sequence of integers. Your task is to reverse the sequence, print it, and then replace all odd numbers in the original sequence with 0 and print the modified sequence.



Your Task

1. Read an integer N representing the number of elements.
2. Read N integers into an array/vector.
3. Print the elements in reverse order.
4. Traverse the original array and replace every odd number with 0.
5. Print the updated array after replacement.



Input Format

- An integer N.
- N integers representing the elements.



Output Format

- First line: Print the array in reverse order with spaces.
- Second line: Print the modified array where all odd numbers are replaced by 0.

Assumptions on Input

- 1 <= N <= 10^5
- Elements are integers.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting inputs",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts n, and array/vector as input\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and array/vector",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable n, and array/vector",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the output\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Prints array/vector in reverse",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the array/vector in reverse order",
        "Rating B": "Some issue. ",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Replacing odd number by 0",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly writes the logic for replacing odd numbers with zero",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":863}`; strict groups: `{"test":167}`.

Desk review: Explicit two-line output and array-size bounds; five focused criteria match the requested transformations. Negative odd integers and unspecified value bounds need common interpretation.

### 6a62d2bc00c15c2890060dea64c1d9fbb3f24c4c7b1b72e1755adbacc441a35b

**college X telephone exchange office has been struggling with a problem that the phone system is getting mixed **
Strict candidates: 14; criteria: 7; complete coverage: 166; all labels valid: 148; complete descriptions: 168.

Original question:

```text
college X telephone exchange office has been struggling with a problem that the phone system is getting mixed up and connecting callers to wrong numbers. The users dial a 4 digit number, and the telephone exchange needs to extend it to an 8 digit number by prefixing it with 2159 or 2576, according to certain rules (see below). However, it has been noticed that  when a user dials a 4-digit number, an old system which can handle only 8-digit numbers arbitrarily encodes it into two 4-digit numbers whose sum is the dialed number.

You’ve been appointed to create a solution that will automatically translate the two 4-digit numbers received from the system into the correct 8-digit phone number. 
Write a C++ program that accepts two non-negative integers as input from the user, adds them to get a 4-digit number xxxx (the number originally dialed), and prints out 2159xxxx or 2576xxxx, according to the following rules. Certain dialed numbers are invalid, and in those cases the output should simply say “invalid.”
first digit of the dialed number xxxx	prefix	Output
1xxx/3xxx/4xxx	2159	2159xxxx
5xxx/7xxx/8xxx	2576	2576xxxx
0xxxx/2xxx/6xxx/9xxx		invalid

Input Format Two positive integers separated by a space.

Output Format An 8-digit number, or invalid

Assumptions on Input
●	0 <= m <= 9999 (m may omit leading zeros).
●	0 <= n <= 9999 (n may omit leading zeros).
●	0 <= m + n <= 9999.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts two inputs",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for 2159",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for the extension 2159",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for 2576",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for the extension 2576",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for invalid",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the invalid case",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correct declaration of variables",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints the output",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sum the integers",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly sums the integers",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":1169}`; strict groups: `{"train":14}`.

Desk review: Not desk-reviewed: human research review needed.

### 6b06f92c743c9a979542cb186b3e8a3b46395aeea9976af3d14c530489d98356

**accept n and r from the user, compute nCr, and print the result. A naive approach would be to calculate the fa**
Strict candidates: 5; criteria: 4; complete coverage: 146; all labels valid: 146; complete descriptions: 146.

Original question:

```text
accept n and r from the user, compute nCr, and print the result. A naive approach would be to calculate the factorial of n, factorial of r, and factorial of n-r and then finally compute the result as given in the formulae above. However, calculating the factorial of a large number can be tricky, and the result may overflow due to the limitation of the size of data type. you are free to use other data types, including long double. you are free to use other data types, including long double.

Constraints:1 <= r <= n1 <= n <= 35000
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Algorithm for calculating n-C-r",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "The loop has the correct multiplying term to keep the value within range",
        "Rating B": "Tried a  loop with some term to keep the value within range, but not perfect",
        "Rating C": "Naive approach of calculating Factorials first, but 'correct'",
        "Rating D": "Code not done or completely wrong"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing Extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok variable names",
        "Rating C": "poor variable names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":584}`; strict groups: `{"test":5}`.

Desk review: Not desk-reviewed: human research review needed.

### 6b3075bceb94b7759c8ea527f6e9fbcb9fc492675c1ab694dc4d7b6ab5c011ad

**Increasing/decreasing array function**
Strict candidates: 128; criteria: 6; complete coverage: 159; all labels valid: 159; complete descriptions: 159.

Original question:

```text
Write a C++ program to take the number n and an array A of n numbers as input from the user. The program should then contain a function which determines whether the array is in strictly increasing order (in which case the function should return 1), or else determine whether the array is in strictly decreasing order (in which case the function should return 2), and return 3 otherwise. The format of the function is int isIncreasingDecreasing (int *A, int n). The program should then print the value returned by the function on a new line. You must implement this via a function, otherwise you will get no credit. For simplicity, assume that all entries in the array are unique.

Input Format - Non-negative integer n and an array A of n elements
Output Format - The value 1,2 or 3 as described above. 
Constraints
1 <= n < 25

Sample input - 33 4 2
Sample output - 3
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "No extra qualities",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Implemented in a function.",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "If implemented in the function",
        "Rating B": "If not implemented in the function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the implementation able to correctly determine whether the array is in increasing order, decreasing order or any other",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully Correct",
        "Rating B": "Almost Correct",
        "Rating C": "Tried something in somewhat right direction. (eg implemented any one out of 3)",
        "Rating D": "Code is not there or totally wrong."
      }
    ]
  },
  {
    "criterion": "Quality and number of comments.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Naming of Variables",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Should be done in one scan of array",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "If it is done in one scan",
        "Rating B": "If it isn't done in one scan",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":954}`; strict groups: `{"test":128}`.

Desk review: Function requirements are explicit but the flattened sample input is unclear and input wording conflicts with the stated positive lower bound. Additional-quality criterion is discretionary.

### 6bbe274f138598cf3bdb529c62b6674b4c8c1e5d31ccc456fafdda4604477b19

**Write a C++ program to accept two floating point numbers from the user, a and b, and evaluate the expression a**
Strict candidates: 4; criteria: 6; complete coverage: 156; all labels valid: 156; complete descriptions: 156.

Original question:

```text
Write a C++ program to accept two floating point numbers from the user, a and b, and evaluate the expression and print the result:  (a5 - 3a4b + 4a2b3 - 5ab4 + b5) / (a -b). Print the computed value of the expression

Constraints (Assume)-10 <= a, b <=10a is not equal to b(a-b) is never 0
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Correct I/O incl. Format",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "I/O Handled correctly",
        "Rating B": "Error in I/O",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of Answer",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Final answer completely correct",
        "Rating B": "Individual Terms Calculated correctly but error in final answer, or some other mistake",
        "Rating C": "Code completely wrong",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "E.g. Use of functions beyond what was instructed or any other code quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined",
        "Rating B": "No Extra Things",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Proper Typecasting",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Float Variable Used",
        "Rating B": "Wrong datatype usage",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of Variable Names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Name",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":948}`; strict groups: `{"test":4}`.

Desk review: Not desk-reviewed: human research review needed.

### 6f55d921c89cfd8404c86be8a378a18fb9cd21e8b842153bd3c1d5d23ca88bbc

**A multinational company wants to form a team consisting of two programmers for an upcoming project. The team s**
Strict candidates: 13; criteria: 6; complete coverage: 157; all labels valid: 157; complete descriptions: 157.

Original question:

```text
A multinational company wants to form a team consisting of two programmers for an upcoming project. The team selection depends on three distinct skills:

1. New Code
2. Debugging
3. Optimizing

Each programmer has a value of either 0 or 1 for each skill:
- 1 indicates the programmer is skilled in that area.
- 0 indicates the programmer is not skilled in that area.

Compatibility Condition:

Two programmers A and B are considered compatible if all the following conditions are satisfied:

1. Both programmers must be good at new code.
   (Both A and B must have a value of 1 for "new code".)

2. At least one programmer must be good at debugging.
   (Either A or B must have a value of 1 for "debugging".)

3. At least one programmer must be good at optimizing.
   (Either A or B must have a value of 1 for "optimizing".)

Write a C++ program to take the skill values of two programmers as input and determine whether they are compatible.

If they are compatible, print:
compatible

Otherwise, print:
not compatible

Note:
- Output must be in lowercase.
- Do not print any extra messages or prompts.

Input:
Six integers representing the skills of two programmers:
A_new A_debug A_opt B_new B_debug B_opt

Output:
Print "compatible" if conditions are satisfied, otherwise print "not compatible".
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly accepts the six inputs",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Checking New Code Condition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks the new code condition using AND\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Debugging Condition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks the Debugging condition using OR\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares the six variables\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Optimising Condition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks the Optimising condition using OR\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Printing compatible / not compatible correctly",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints compatible or not compatible based on combining all the conditions above\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":942}`; strict groups: `{"test":13}`.

Desk review: Not desk-reviewed: human research review needed.

### 780cdf846dff023e5ba739085a2d323d4c049227481a0803870b6e675f3e92c7

**Write a program that directly implements the fmod function for the modulo operation on two real positive numbe**
Strict candidates: 2; criteria: 9; complete coverage: 110; all labels valid: 110; complete descriptions: 110.

Original question:

```text
Write a program that directly implements the fmod function for the modulo operation on two real positive numbers, where fmod (x,y) = x t * y where t is the truncated (i.e., rounded towards zero) result of x/y. Compute the answer using only repeated subtraction.

The program should have a function named my_fmod that takes two arguments x and y. The answer should be returned back to the main function and should be printed in the main function.

Input Format

The input is two positive real numbers x and y separated by a space.

Output Format

Single line containing the fmod of x and y. Print 3 digits after the decimal point.

In order to force cout to always print 3 digits after the decimal point, do the following before printing the output with cout:

cout << fixed;

cout.precision(3); // print three digits after the decimal point

Note: Do not write any c++ statements for printing general messages. For example, the following should NOT be present in your program:
cout << "Enter a number:",
cout << "The computed answer is", etc.
cout should be used to print only the computed final output. In addition, do not print unnecessary spaces unless specified in the program.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Is fmod function returning value to main function",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if fmod is returning value correctly to main function",
        "Rating B": "if fmod function is not returning value correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is modulo operation done in the function fmod (x,y) = x   t * y ?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if a separate function is called",
        "Rating B": "no seperate function is called or implemented directly in the main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is repeated subtraction approach is correctly implemented?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if repeatedly subtracting divisor from dividend is done correctly in fmod function",
        "Rating B": "if the repeated subtraction is not done in fmod function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is the loop is breaking using correct condition?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if loop is getting break correctly using a correct condition",
        "Rating B": "loop is not getting ended or run for some fixed number of iterations",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":990}`; strict groups: `{"test":2}`.

Desk review: Not desk-reviewed: human research review needed.

### 78a86cee127675db9147514bc504e99812f15e23655ae9887dcf088c82778da7

**Selection sort of numbers**
Strict candidates: 95; criteria: 11; complete coverage: 140; all labels valid: 140; complete descriptions: 140.

Original question:

```text
Write a C++ program to sort an array A of n numbers strictly using the given algorithm:

1. Find the minimum element in the array.
2. Swap the minimum element with the first element of the array.
3. Find the minimum element in the remaining array.
4. Swap the minimum element with the second element of the array.
5. Repeat steps 3 and 4 until the entire array is sorted.

Constraints:

* n < 25

Input Format:

* Non-negative integer n
* Array A of n elements

Output Format:

* Print the sorted array with a space between adjacent elements.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Correctness of finding element with minimum value initially",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly calculated",
        "Rating B": "Minimum value calculated is wrong",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of finding index of initial minimum value",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correct index is calculated",
        "Rating B": "Index calculated is wrong",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of loop for iteratively finding minimum elements of sub-array",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The loop traverses through the array correctly finding all the minimum elements correctly",
        "Rating B": "Partially correct loop for traversing through the array to find the minimum elements",
        "Rating C": "No loop or Totally wrong loop for traversing through the array",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of loop for iteratively swapping elements of sub-array with the minimum elements",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The loop traverses through the array correctly swapping all the minimum elements with the first index",
        "Rating B": "Partially correct loop for traversing through the array to swap all the minimum elements with the first index",
        "Rating C": "No loop or Totally wrong loop for traversing through the array",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of swapping minimum value and first element of array",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Swapping is correct",
        "Rating B": "Wrong swapping",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Reading Input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Reads Inputs",
        "Rating B": "Fails To Read Input",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1540}`; strict groups: `{"test":95}`.

Desk review: Algorithm steps are explicit, but n=0 is not resolved and placeholder bonus/penalty criteria are unsuitable without a prior categorical policy.

### 7d48d65851cb0d3eff2ad5fda42c5b71bd3650b8fb61f5e8e63de258f6687c41

**Write a C++ program to accept four numbers from the user a, b, c, and d and compute the addition of (a/b) with**
Strict candidates: 5; criteria: 5; complete coverage: 157; all labels valid: 157; complete descriptions: 157.

Original question:

```text
Write a C++ program to accept four numbers from the user a, b, c, and d and compute the addition of (a/b) with (c/d). The formula to compute the addition of two fractions is given below (a*d + b*c)/(c*d). Print the final value as output on the screen.

Note: Do not write any C++ statements for printing general messages. For example, the following should NOT be present in your program:cout << "Enter a number:", cout << "The computed answer is", etc. In addition, do not print unnecessary spaces unless specified in the program. You just have to print the result.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Correct I/O incl. Format",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "I/O Handled correctly",
        "Rating B": "Error in I/O",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correctness of Answer",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Final answer completely correct",
        "Rating B": "Individual Fractions have wrong datatype (int instead of float), or some other mistake",
        "Rating C": "Code completely wrong",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "E.g. Use of functions beyond what was instructed or any other code quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined",
        "Rating B": "No Extra Things",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of Variable Names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Name",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":785}`; strict groups: `{"test":5}`.

Desk review: Not desk-reviewed: human research review needed.

### 829f9c1f6b5f3a4972e96cbae8ce6ed5829fde66cfb4500f90e879e41b89c099

**Write a program that accepts a number n from the user and performs a specific operation as given belowIf n is **
Strict candidates: 0; criteria: 10; complete coverage: 149; all labels valid: 133; complete descriptions: 0.

Original question:

```text
Write a program that accepts a number n from the user and performs a specific operation as given belowIf n is negative and even, compute n/2 and print the resultIf n is negative and odd, print the square of nIf n is positive and even, compute n/3 and print the result.If n is positive and odd, print the cube of nIf n is zero, print the number 0 two times i.e print 00

Constraints (Assume) 10^3 <=n <=10^3
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "(some expression calculation, looks like for checking use of if conditions)",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined",
        "Rating B": "No Extra Things",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Correct I/O incl. Format",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "I/O Handled correctly",
        "Rating B": "Error in I/O",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Negative Even",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Implemented",
        "Rating B": "Not Implemented Correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Negative Odd",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Implemented",
        "Rating B": "Not Implemented Correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Positive Even",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Implemented",
        "Rating B": "Not Implemented Correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Positive Odd",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Implemented",
        "Rating B": "Not Implemented Correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "good variable names",
        "Rating B": "Ok Variable Name",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "zero",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Implemented",
        "Rating B": "Not implemented correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1490}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 8690de97cbaf11855430362e99608c7870b065d950f59ba4713c131a3bea0dbd

**At college X, students and professors often use abbreviations for long titles of academic papers and projects.**
Strict candidates: 5; criteria: 10; complete coverage: 70; all labels valid: 71; complete descriptions: 71.

Original question:

```text
At college X, students and professors often use abbreviations for long titles of academic papers and projects. In this problem, you are asked to verify whether a given abbreviation matches the first letters of the words in a string, ignoring case. The abbreviation is valid only if it follows the exact order of the first letters of each word.

Examples:

For the words:
United Nations
united nations
United nations
united Nations

Valid abbreviations are:
UN, un, Un, uN

For the words:
Machine Learning college X

Valid abbreviations are:
MLIB (or any combination of upper and lowercase letters in the same order, such as mLiB).

Your Task

Main Program:

Write a C++ program that accepts four characters from the user and stores them in four character variables. Pass these characters to a function named isValidAbbreviation, which returns true if the abbreviation is valid, otherwise returns false. In the main function, print "yes" or "no" (lowercase letters) based on the returned value.

isValidAbbreviation Function:

1. Accept the words character by character as input.
2. Check whether the first letter of each word matches the corresponding abbreviation character (case insensitive).
3. Return false if there is any mismatch.
4. Return true if the entire abbreviation is correct.

To read character sequences with spaces:
First write:
cin >> noskipws;

Then a loop like the following may be used:
for (cin >> c; c != '\n'; cin >> c)

Output Format:

Print:
yes
or
no

accordingly.

Note:

- Do not print any extra messages such as:
  cout << "Enter a number";
  cout << "The computed answer is";
- Use cout only to print the final output.
- Do not print unnecessary spaces.
- Do not hard-code the solution.
- If any test case passes by simply printing with cout and without logic, marks will not be awarded.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts the four character variables as input in the main\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Accepting words character by character",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly implemented a loop which accepts the sequence as input, character by character till a '\\n' is encountered\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Checking Abbreviation",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly integrating the above conditions to check whether the abbreviation is valid or not.\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Checking the first letter of a word",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly implements an algorithm for checking the first letter of a word\n",
        "Rating B": "some issue",
        "Rating C": "major isuue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the four character variables in the main\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Letter case",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks the case of a letter and changing it accordingly\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Passing input to isValidAbbreviation function",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly passes the four inputs to the isValidAbbreviation function\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "function: returning value",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns True or False. Should return false if more than four words in the sentence.\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "isValidAbbreviation function Declaration",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares the isValidAbbreviation function\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "main: Print Yes or No",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints yes or no according to the function output\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":709}`; strict groups: `{"test":5}`.

Desk review: Not desk-reviewed: human research review needed.

### 895a9bd17af6aee946d0fb20c47323457e8e6ba866bdf500205f7d067fc184d1

**Write a C++ program to collect a positive integer n from the user, and then collect n character strings from t**
Strict candidates: 0; criteria: 6; complete coverage: 105; all labels valid: 6; complete descriptions: 0.

Original question:

```text
Write a C++ program to collect a positive integer n from the user, and then collect n character strings from the user (containing only lower case alphabets and no other characters, not even spaces). The strings need not be of equal length but the maximum length of any string should be 11. The strings should be stored in an appropriate 2D array. Your program should then include the following:

1. A function string_compare which takes two strings as input and returns 1 if the first string appears before the second string in augmented alphabetical order, -1 if the second string appears before the first in augmented alphabetical order, and 0 if the two strings are equal to each other. 

2. A function string_sort which sorts the character strings in reverse alphabetical order using the bubble-sort algorithm.Your program should also print the number of string_compare operations (i.e., how many times the string_compare routine was called) and the number of string swaps performed.

Constraints
n is a positive integer, n < 15

The maximum length of any of the strings should be 11, excluding the NULL character

The character strings should contain only lower case alphabets
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "0",
        "Rating C": "0",
        "Rating D": "Nothing Extra"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sort is implemented in function string_sort.",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "If implemented in function",
        "Rating B": "If not implemented in function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sorting algorithm implemented is Bubble sort.",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully corrrect",
        "Rating B": "Almost Correct",
        "Rating C": "Tried something in somewhat right direction. (eg different sorting algo)",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  },
  {
    "criterion": "string_compare is implemented properly",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully corrrect",
        "Rating B": "Almost Correct",
        "Rating C": "Tried something in somewhat right direction",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  }
]
```

Split row counts: `{"test":630}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 89c0a7174c2d8ef136bc4dad521a89899ef95a888ec6a8aef47c647bc9c9e4df

**Reverse and categorize sequence order**
Strict candidates: 145; criteria: 9; complete coverage: 151; all labels valid: 155; complete descriptions: 155.

Original question:

```text
You are given a sequence of integers. Your task is to analyze the order of the elements in the sequence, print the sequence in reverse order, and determine the category of the sequence based on how the elements are arranged.



Categories

After reading the sequence, determine which of the following categories it belongs to:

A - Ascending Order  
   All elements are in strictly increasing order.

D - Descending Order  
   All elements are in strictly decreasing order.

B - Constant Order  
   All elements are equal.

N - None  
   The sequence does not belong to any of the above categories.



Your Task

1. Read an integer n representing the number of elements.
2. Read n integers into an array or vector.
3. Print the elements in reverse order.
4. Traverse the array to determine its category:
   - If every next element is greater than the previous, it is Ascending (A).
   - If every next element is smaller than the previous, it is Descending (D).
   - If all elements are equal, it is Constant (B).
   - Otherwise, it is None (N).
5. Print the corresponding category character after printing the reversed array.



Input Format

- An integer n.
- n integers representing the elements of the array.



Output Format

- First, print the array in reverse order with spaces.
- Then print a single character on a new line representing the category:
  A, D, B, or N.


Assumptions on Input

- 1 <= n <= 10^5
- Elements are integers.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input\n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts array size and array/vector as input",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of  array size and array",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the flag variables, array/vector size and array/vector",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Determining Category Constant Values",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly classifies the array as constant",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Determining category\nAscending order",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly classifies the array as ascending\n",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Determining category\nDescending order",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly classifies the array as descending",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Determining category none",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly classifies the array as none of the above",
        "Rating B": "Some issue. ",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly prints the output",
        "Rating B": "Some Issue",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Prints array/vector in reverse\n",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the array/vector in reverse order\n",
        "Rating B": "Some issue. ",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Traversing of the loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly traverses the loop n times",
        "Rating B": "Some issue.",
        "Rating C": "Major issue.",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1386}`; strict groups: `{"test":145}`.

Desk review: For n=1 ascending/descending/constant definitions overlap and precedence is not specified; resolve without altering original rubric before annotation.

### 8df96044b2a7e962aa3c8fd510fb10ef5ae04b6931bfb7d69c92bf2b28393c4d

**In the 100-meter Olympic finals, a runner's performance is measured by their finish time in seconds. Over the **
Strict candidates: 0; criteria: 3; complete coverage: 140; all labels valid: 142; complete descriptions: 142.

Original question:

```text
In the 100-meter Olympic finals, a runner's performance is measured by their finish time in seconds. Over the years, multiple gold medalists have recorded their times. A performance is considered a record-breaking run if its finish time is strictly less than all previous recorded times.

You are given the times recorded by the gold medalists in chronological order. Your task is to determine how many record-breaking runs occurred. The first recorded time is always considered a record-breaking run.

Input Format

The first line contains an integer n, the number of recorded times.

The second line contains n real numbers (floating-point values) separated by spaces, representing the times recorded by the gold medalists in chronological order.

Output Format

Output a single integer representing the total number of record-breaking runs.

Assumptions on Input

1. 1 <= n <= 100000  
2. Each recorded time is a positive real number between 9.0 and 15.0.  
3. Times are given in chronological order.  
4. The first time is always counted as a record-breaking run.

Note:

- Do not print any extra messages or prompts.
- Use cout only to print the final output.
- Do not hard-code results.
- The solution must use proper logic to determine record-breaking runs.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Counter for record breaking runs",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly increments the variable that maintains the counter for record breaking runs and prints it\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly loops through N times\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Record breaking Run",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly checks whether current run entered is the record breaking run or not and if yes, notes it as the best time\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":431}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 9377539959adff5c6e7a22d8c2dd46953ffe47d0e577ceaddae464c2e38a1706

**Recursive constrained tower counting**
Strict candidates: 140; criteria: 4; complete coverage: 148; all labels valid: 148; complete descriptions: 148.

Original question:

```text
​
Assume you are given blocks of size 1, 2 and 3. Write a C++ program to recursively count the number of ways in which a tower of size n can be built with these blocks, such that exactly k of the blocks are of size 1.

 

Example: If n = 4 and k = 2, then there are three possible ways in which the tower can be built. If L1, L2, L3 represent the lego blocks of sizes 1, 2, 3 respectively, then the tower of size 4 can be built using the following block arrangements:

 

L1, L1, L2

L1, L2, L1

L2, L1, L1

 

HINT: If T(n, k) represents the number of ways in which a tower of size n can be built with exactly k 1-sized blocks, then T(n, k) can be recursively written as:

 

T(n,k) = T(n-1, k-1) + T(n-2, k) + T(n-3, k)

where

T(n-1, k-1) represents the number of ways in which a size 1 block is used first, i.e., the number of ways to build a tower of size (n-1) containing exactly (k-1) blocks of size 1.
T(n-2, k) represents the number of ways in which a size 2 block is used first, i.e., the number of ways to build a tower of size (n-2) containing exactly k blocks of size 1.
T(n-3, k) represents the number of ways in which a size 3 block is used first, i.e., the number of ways to build a tower of size (n-3) containing exactly k blocks of size 1.
Use this recurrence formula to implement the recursive function. Think carefully about the base cases.

 

Note: 

You need to solve this question using recursion only. 
Solutions using any other approach will not be considered and any testcases that pass will be negated i.e. will be given a 0. 
 

Input Format

A line containing two positive integers n and k, separated by a space
 

Output Format

An integer representing the count of valid ways to build a tower.
 

Assumptions on Input

Assume that the value of n entered by the user will be between 1 and 15, both inclusive
Assume that the value of k entered by the user will be between 1 and 10, both inclusive
If it is not possible to construct a tower, return 0.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Base case Identification",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns 0 or 1 when n or k become 0 or when it is not possible to construct the tower\n",
        "Rating B": "some issue",
        "Rating C": "major isssue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Calls the funcion from the main and prints the result",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly calls the function from the main\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declarations of variable, taking input, and final output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares and reads two integers as input and cout for final output",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Implementation of the Recursive Relationship",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly implements the recursive call as defined in the hint. \n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":596}`; strict groups: `{"test":140}`.

Desk review: Recurrence, examples and bounded inputs are given; base cases must be derived and the original recursion-only grading instruction needs categorical interpretation, not invented marks.

### 951469afe10f7aa176fc5dd5e7f7e81fabc2ad3a7b6aa9d8db46fc99ac535aca

**Title - Sorting strings using insertion sort**
Strict candidates: 0; criteria: 7; complete coverage: 157; all labels valid: 87; complete descriptions: 0.

Original question:

```text
Title - Sorting strings using insertion sort

Problem Description: 
Write a C++ program to collect a positive integer n from the user, and then collect n character strings from the user (containing only lower case alphabets and no other characters, not even spaces). The strings need not be of equal length but the maximum length of any string should be 11. The strings should be stored in an appropriate 2D array. Your program should then include the following:A function string_compare which takes two strings as input and returns 1 if the first string appears before the second string in augmented alphabetical order, -1 if the second string appears before the first in augmented alphabetical order, and 0 if the two strings are equal to each other. A function string_sort which sorts the character strings using the insertion-sort algorithm taught in class. Your program should then print out the strings sorted in reverse alphabetical order, starting from the last to the first. Your program should also print the number of string_compare operations (i.e. how many times the string_compare routine was called) and the number of string swaps performed. 

Input Format - integer n, and a set of n character strings
Output Format - Print out the strings in the suggested order, one string on a new line

Constraints
n is a positive integer, n < 15
The maximum length of any of the strings should be 11, excluding the NULL character.
The character strings should contain only lower case alphabets

Sample input and output
Input: 4 efs abc zbdf word
Output (on console): zbdf word efs abc 4 2
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "0",
        "Rating C": "0",
        "Rating D": "Nothing Extra"
      }
    ]
  },
  {
    "criterion": "Is string_compare implemented properly",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully correct",
        "Rating B": "Almost correct",
        "Rating C": "Tried something in somewhat right direction.",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Naming of variables",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sort implemented in function string_sort",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully Correct",
        "Rating B": "Almost correct",
        "Rating C": "tried in somewhat right direction",
        "Rating D": "totally wrong"
      }
    ]
  },
  {
    "criterion": "Sort implemented not in function",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "If separate function is used and function signature is correct",
        "Rating B": "If separate function is used but function signature is not correct",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sorting algorithm implemented is insertion sort.",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully correct",
        "Rating B": "Almost correct",
        "Rating C": "Tried in somewhat right direction (e.g., different sorting algorithm)",
        "Rating D": "totally wrong"
      }
    ]
  }
]
```

Split row counts: `{"test":1099}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### 9a352a73c5b54458450b52b1fc508f1bad5603a9f7e763d1af1d3fdf8f7da03f

**Write a C++ program to take two inputs from the user, the year N, and d, the day of the week that January 1st **
Strict candidates: 7; criteria: 6; complete coverage: 127; all labels valid: 129; complete descriptions: 129.

Original question:

```text
Write a C++ program to take two inputs from the user, the year N, and d, the day of the week that January 1st falls on. Assume that the days are encoded as follows: (Mon: 1, Tues: 2, Wed: 3,   Sun: 7). Based on this, print all the dates on which Sunday falls on in that year.You must also take into account if the year is a leap year or not. The year is said to be a leap year if the year is divisible by four, except for end-of-century years where the year should be divisible by 400.

Example:Let s say you were interested in finding out all the dates when Sunday is going to be this year i.e. 2024, then the input to your code should be:2024 1Explanation for the above input: 2024 is the year and 1st Jan happened to be on Monday this year, hence was number-encoded as 1The output should list the dates of all Sundays in the year N, month-wise on a new line.

Constraints (Assume)1000 <= N (Year) <= 35001 <= d <= 12
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Correct I/O incl. Format",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "I/O Handled correctly",
        "Rating B": "Error in I/O",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Leap Year Calculation",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "All years correct (incl. Year % 400 = 0)",
        "Rating B": "Centuary Leap Year Correct (Year % 100 = 0 but Year % 400 != 0)",
        "Rating C": "Normal Leap Year correct (Year % 4 = 0 but Year % 100 != 0)",
        "Rating D": "Non-Leap Year also wrong (Year % 4 != 0)"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "good variable names",
        "Rating B": "Ok Variable Name",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sunday Date Calculation (ASSUMING Leap year calculation is correct)",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Code correct for Leap and Non leap yeat",
        "Rating B": "Code almost correct for Leap and Non leap year, some small mistake",
        "Rating C": "Code mostly incorrect,some attempt made in the right direction",
        "Rating D": "No code or completely wrong code"
      }
    ]
  }
]
```

Split row counts: `{"test":772}`; strict groups: `{"test":7}`.

Desk review: Not desk-reviewed: human research review needed.

### a9b30bd43ad29a3e59861e45067d8f6738ced3e93bf402f92e7398a48bdb16f9

**Merge sort of strings**
Strict candidates: 103; criteria: 10; complete coverage: 131; all labels valid: 131; complete descriptions: 131.

Original question:

```text
Write a C++ program to collect a positive integer n from the user, and then collect n character strings from the user (containing only lower case alphabets and no other characters, not even spaces). The strings need not be of equal length but the maximum length of any string should be 11. The strings should be stored in an appropriate 2D array. Your program should then include the following:

A function string_compare which takes two strings as input and returns 1 if the first string appears before the second string in alphabetical order, -1 if the second string appears before the first in alphabetical order, and 0 if the two strings are equal to each other. Do not use the inbuilt strcmp function.
A function string_sort which sorts the character strings using the mergesort algorithm taught in class. You are recommended to write a recursive implementation. You will automatically lose 50% of the marks for this program if you implemented the sorting within main.
Your program should then print out the strings in sorted alphabetical order, starting from the first to the last. Feel free to refer to the lecture slides for help.

Input Format
integer n, and a set of n character strings


Output Format
Print out the strings in the suggested order, one string on a new line


Constraints
n is a positive integer, n <= 15
For ease of display of the output, the maximum length of any of the strings should be 11, excluding the NULL character
The character strings should contain only lower case alphabets


Sample input and output




Input

Output

4

zebra

lion

tiger

monkey



lion

monkey

tiger

zebra







Note:  

Do not write any C++ statements for printing general messages. For example, the following should NOT be present in your program: 
cout << "Enter a number:",  
cout << "The computed answer is", etc.  


cout should be used to print only the computed final output. In addition, do not print unnecessary spaces unless specified in the program.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Comparison operation is done in separate function?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Implemented in a separate function",
        "Rating B": "Not implemented at all or implemented separately in either sorting function or main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is string_compare implemented correctly",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "-1, +1 and 0 are correctly returned for their respective comparisons",
        "Rating B": "Atleast one of -1, +1 and 0 are correctly returned for their respective comparisons but not all three",
        "Rating C": "None of -1, +1 and 0 are correctly returned for their respective comparisons or if the code used strcmp function",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Merge sort algorithm",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Fully correct algorithm with correct division of arrays and sub-arrays, sorting and then merging the sub-arrays in merge sort",
        "Rating B": "Almost correct with error in one or two of division of arrays and sub-arrays, sorting and then merging the sub-arrays in merge sort",
        "Rating C": "Different sorting algorithm is used or no sorting algorithm is used",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Implemented merge sort recursively, Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Reading & storing Input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly Stores inputs in an appropriate 2D array accounting for max length of 11 for a string & Reads Inputs",
        "Rating B": "Doesn't store input correctly in a 2D array but reading input is correct",
        "Rating C": "Fails To Read Input strings correctly",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sorting implementation is done in separate function?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Implemented in a separate function",
        "Rating B": "Not implemented at all or implemented in main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1310}`; strict groups: `{"test":103}`.

Desk review: Function roles are explicit but the flattened sample layout and reference to unavailable lecture slides reduce stand-alone clarity; preserve the original penalty wording without applying a numerical conversion.

### a9c122036e454846ecd9fdc2836b363ca03b3f2837b58953d58c8c0e295b3f67

**Recursive jump-path counting**
Strict candidates: 117; criteria: 9; complete coverage: 133; all labels valid: 134; complete descriptions: 134.

Original question:

```text
You are given a game consisting of n positions arranged in a line from index 0 to n-1. From each position i, you are given a number jumps[i] which represents how far you are allowed to jump forward from that position.

Your task is to compute how many valid ways exist to reach the last position starting from position 0, following the rules below.

Rules

1. You start from position 0.
2. From position i, you may move to any position j such that:
   j > i and j - i <= jumps[i].
3. You may only move forward.
4. A path is considered valid if you can reach the last position (n-1) using the allowed jumps.

The program uses a recursive function to count all such valid paths.



Input Format

- An integer n representing the number of positions.
- n integers representing the array jumps, where jumps[i] indicates the maximum jump length from position i.



Output Format

- Print the total number of valid ways to reach the last position starting from index 0.



Constraints

- 1 <= n <= 1000  
- 0 <= jumps[i] <= n  



Explanation

The recursive function works backward and checks whether a position can reach the end based on the jump limits. If a position can reach the target, it contributes to the total count of paths.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts n, and array/vector as input\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Accumulating total path",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly accumulates the total path at each recursion step\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Base condition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly handles the base conditions and returns 1 and 0 appropriately\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables and array",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable n and array/vector\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Function Definition",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The function is correctly defined (correct return type and arguments with correct dataype). The number of arguments may vary\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Memoization: The code may vary (used the code provided by the instructor or completely implemented by students)",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Correctly uses memoization by storing and retrieving results for each index and avoiding redundant recursive calls",
        "Rating B": "Some issue with memoization\n",
        "Rating C": "Memoization not used\n",
        "Rating D": "Major issiue"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the output\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Recursion call",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly sets up the recursive call, with valid parameters and accumulates paths for all valid jumps\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Returning total paths to the main",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns the total paths calcualted to the main function\n",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1214}`; strict groups: `{"test":117}`.

Desk review: Rubric expects memoization not explicitly required by the statement; n up to 1000 permits enormous path counts without a numeric-range policy. Resolve before use.

### afd76d37ef925326bfb8e1499307ab88b08f64d44353f8e3c76ecdd09ab183a1

**The Taylor series of a function f(x) about a is given by f(x) = f(a) + (x-a) f(1)(a) + [(x-a)2/2! ] f(2)(a) + **
Strict candidates: 49; criteria: 7; complete coverage: 112; all labels valid: 74; complete descriptions: 112.

Original question:

```text
The Taylor series of a function f(x) about a is given by f(x) = f(a) + (x-a) f(1)(a) + [(x-a)2/2! ] f(2)(a) + [(x-a)3/3! ] f(3)(a) + ... + (x-a)n/n! f(n)(a) + ...Here n is the number of terms of the Taylor series expansion and f(n)(a)is the n-th derivative of the function f(x) evaluated at x = a. This formula (with only finitely many terms) is very accurate for x close to a.Write a C++ program that takes a, x, and n as inputs from the user and evaluates the Taylor expansion of f(x) = sin x about a up to n terms. The program should also compute the relative absolute error between the value of the Taylor expansion (let us call it ea) w.r.t. the true value which is sin(a). The formula for this is |ea - sin (a)| / |sin(a)|.The program should print the value of the Taylor expansion as well as the relative absolute error. 

Input Format - a - non zero real number, x,and an integer n
Output Format - 
Floating point numbers for the values of the Taylor expansion and the relative error
Please use before printing the approximated value and the error.
cout << fixed;      // uses fixed floating point representation
cout.precision(6);  // print six digits after the decimal point

Constraints
a not equal to zero
n is a positive integer
For higher accuracy, it is advisable for x to be close to a

Sample input and output a = pi/3 , x = pi/3 + 0.001, sin(x) is approximately 0.8

Input           1.047 1.048 100
Output            0.866426 0.000577

Note:Do not write any C++ statements for printing general messages. For example, the following should NOT be present in your program:cout << "Enter a number:",cout << "The computed answer is", etc.cout should be used to print only the computed final output. In addition, do not print unnecessary spaces unless specified in the questionPlease use cout << fixed; before printing the approximated value and the error.The solution file name should be an A_Q1.cpp
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "(x^n)/n! term calculated correctly",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "fully correct",
        "Rating B": "Almost correct",
        "Rating C": "Tried something in somewhat right direction.",
        "Rating D": "Totally wrong"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing Extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is relative absolute error calculated ?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "If correctly calculated",
        "Rating B": "If wrong",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Nth derivative computed correctly",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully correct",
        "Rating B": "Almost correct",
        "Rating C": "Tried something in somewhat right direction.",
        "Rating D": "Totally wrong"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Naming of Variables",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Series sum calculated correctly",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully correct",
        "Rating B": "almost correct",
        "Rating C": "Tried something in somewhat right direction.",
        "Rating D": "Totally wrong"
      }
    ]
  }
]
```

Split row counts: `{"test":784}`; strict groups: `{"test":49}`.

Desk review: Not desk-reviewed: human research review needed.

### b0faedb7b54d0919783d8f482344d7d3cf0af1d161c10a93d7a9099e374c9052

**Reverse integer digits**
Strict candidates: 151; criteria: 11; complete coverage: 177; all labels valid: 177; complete descriptions: 177.

Original question:

```text
Write a C++ program that takes a positive integer n as input from the user and prints a number m whose digits are in reverse order as compared to n. If the number ends in one or more zeroes, then those zeroes should be ignored while printing the reverse.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Are digits being correctly updated and utilised to calculate the number's reverse",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The digits from last to first digit of the number are correctly added to the reversed number",
        "Rating B": "The update of the number's reverse isn't happening correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Array usage",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "No arrays used",
        "Rating B": "Arrays used",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is each digit of the original number correctly extracted",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Each digit is correctly extracted using modulo 10",
        "Rating B": "The digits are neither extracted correctly nor stored in the reverse fashion",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the loop iterated correctly for updating all digits of the number to the final number",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correct while or for loop which runs till the correct reversal happens and then terminates",
        "Rating B": "Wrong loop which runs for an incorrect number of times causing a different final number",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok variable names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Reading Input datatype",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Reads an integer as input",
        "Rating B": "Fails To Read Input or reads a different datatype",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Storing the reverse of number in a variable",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correct output stored",
        "Rating B": "No output or wrong output stored",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1958}`; strict groups: `{"test":151}`.

Desk review: Simple question, but the no-array rubric restriction is not explicit in it; arbitrary bonus/penalty placeholders need a policy.

### b1c3ddd004707b04aefaacdf446e00790102584f56ebf6967b617f977399ea63

**Binary strings with consecutive-one pairs**
Strict candidates: 138; criteria: 4; complete coverage: 148; all labels valid: 149; complete descriptions: 149.

Original question:

```text
Write a C++ program to count the number of binary strings (strings containing only '0' and '1') of length 'n' that contain exactly 'k' pairs of consecutive 1s. You must deduce the logical stopping points (base cases) for your recursion by considering the physical constraints of binary strings. For example, consider what happens when 'k' is 0, what the maximum number of consecutive pairs could possibly be in a string of length 'n', or if it is physically possible to have 1 pair in a string of length 1.

Code Requirements:

1. Input:
Read two integers 'n' and 'k' from the user.

'n' is the length of the binary string.

'k' is the number of consecutive pairs of 1s required.

2. Recursive Function & Base Cases:
Define a recursive function Bin(int n, int k) that returns the number of valid binary strings. Do not use arbitrary or hardcoded base cases. You must logically deduce and implement the correct base cases based on the physical constraints described in the context above.

3. Recursive Relation:
The function must follow this specific recursive relationship:
Bin(n, k) = Bin(n-1, k) + Bin(n-2, k-1)

4. Function Call:
Call the recursive function from the main() function and print the result.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Base Case Identification",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly returns 0 or 1 when n or k become 0 or when the function reaches conditions where constructing the string isn’t possible of length n with k 1's\n",
        "Rating B": "some issue",
        "Rating C": "major isssue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Calls the funcion from the main and prints the result",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly calls the function from the main\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declarations of variable and taking input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly declares and reads two integers as input\n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Implementation of the Recursive Relationship",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly implements the recursive call as defined in the hint. \n",
        "Rating B": "some issue",
        "Rating C": "major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":597}`; strict groups: `{"train":138}`.

Desk review: The supplied recurrence needs expert checking against the consecutive-pair definition; bounds and base cases are not fully stated. No correction is inferred.

### c1b5257141f1dab887f852f1825ca9bccc6fc98b864c2e5c2c29d5a53bb53394

**Selection sort of strings with operation counts**
Strict candidates: 59; criteria: 6; complete coverage: 93; all labels valid: 93; complete descriptions: 93.

Original question:

```text
Write a C++ program to collect a positive integer n from the user, and then collect n character strings from the user (containing only lower case alphabets and no other characters, not even spaces). The strings need not be of equal length but the maximum length of any string should be 11. The strings should be stored in an appropriate 2D array. Your program should then include the following:

1. A function string_compare which takes two strings as input and returns 1 if the first string appears before the second string in alphabetical order, -1 if the second string appears before the first in alphabetical order, and 0 if the two strings are equal to each other. 

2. A function string_sort which sorts the character strings in reverse alphabetical order using the selection-sort algorithm.

Your program should also print the number of string_compare operations (i.e. how many times the string_compare routine was called) and the number of string swaps performed. 

Constraints
n is a positive integer, n < 15

The maximum length of any of the strings should be 11, excluding the NULL character

The character strings should contain only lower case alphabets
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing Extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Naming of variables.",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sort is implemented in function string_sort.",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "If implemented in function",
        "Rating B": "If not implemented in function.",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Sorting algorithm implemented is selection sort.",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully Correct",
        "Rating B": "Almost Correct",
        "Rating C": "Tried something in somewhat right direction. (eg different sorting algo)",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  },
  {
    "criterion": "string_compare implementation",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully Correct",
        "Rating B": "Almost Correct",
        "Rating C": "Tried something in somewhat right direction",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  }
]
```

Split row counts: `{"test":558}`; strict groups: `{"test":59}`.

Desk review: Clear sort direction and function roles, but output formatting/count conventions and open-ended extra qualities need calibration; lower standard-C++ candidate fraction.

### c98c0f2346f111a449c63b33c12949d7d66deb6551e769fa9412e8bd84fbc451

**Write a program to accept two numbers from the user start and end and print the Pythagorean triplets within th**
Strict candidates: 4; criteria: 7; complete coverage: 136; all labels valid: 136; complete descriptions: 136.

Original question:

```text
Write a program to accept two numbers from the user start and end and print the Pythagorean triplets within the range of start to end, both inclusive, but the triplets should not have any common factor. If no such triplets exist, then print 0. The triplets should be in increasing order.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Are triplets calculated ?",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Calculated Correctly",
        "Rating B": "Calculated incorrectly",
        "Rating C": "Not calculated",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Are triplets printed in increasing order?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "correct",
        "Rating B": "Incorrect",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Check whether the common factors are calculated correctly",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "correct",
        "Rating B": "incorrect",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Common requirements  of a Program are correct - i.e. header (includes, using namespace, etc) main syntax variables declaration overall syntax",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":952}`; strict groups: `{"test":4}`.

Desk review: Not desk-reviewed: human research review needed.

### d49d822cb73e19343ff35d2ad63226dfe5bfc75992aa702824eef4a940a6f479

**Write a C++ program to take user input n, the size of a 1D integer array, followed by the array entries as inp**
Strict candidates: 0; criteria: 5; complete coverage: 166; all labels valid: 136; complete descriptions: 0.

Original question:

```text
Write a C++ program to take user input n, the size of a 1D integer array, followed by the array entries as inputs. The program should then determine the majority element of the array, i.e., the element which occurs the most often. It should then display the majority element and how many times it occurs in the array. You may assume that the array contains only non-negative numbers. You may also assume that the array contains only one majority element. 

Input Format - Integers n, followed by elements of the integer-valued array.
Output Format - Print the values of the majority elements followed by frequency (a separate line for each element). 

Constraints
n is a positive integer, n >= 1 and n < 20

Sample input	12	3 1 2 1 2 3 2 1 3 3 2 1
Sample output 	3 4	1 4	2 4
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing Extra",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "N^2 Algorithm",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Fully Correct",
        "Rating B": "If used higher time complexity or partially correct",
        "Rating C": "0",
        "Rating D": "Code Not There or Totally Wrong"
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variables Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Naming of Variables",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Space Complexity",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Done in O(1) space",
        "Rating B": "Done in O(n) space",
        "Rating C": "Anything worse or wrong",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":830}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### d921c1f2efca2be55dffcc01716f4ac147de86466cc1ad0f529047516a483cec

**In the college X hostel allocation system, students are assigned hostels based on their roll number, course ye**
Strict candidates: 25; criteria: 8; complete coverage: 171; all labels valid: 172; complete descriptions: 172.

Original question:

```text
In the college X hostel allocation system, students are assigned hostels based on their roll number, course year, programme, gender, etc.. In this problem, you shall implement a set of (imaginary) rules. We will pretend that there are only five hostels, numbered from h1 to h5, two genders, male and female, programme (bachelor’s and master’s), and year. Go through the hostel allocation rules given below:

Programme Details
- Bachelor's courses are for 4 years.
- Master's courses are for 3 years.

Hostel Allocation Rules:
1. If a candidate is female:
●	For Bachelor's any year, she will be allocated to H1.
●	For Master's any year, she will be allocated to H2.
2. If a candidate is male::
●	For Bachelor's 1st or 2nd year, he will be allocated to H3
●	For Bachelor's 3rd or 4th year: he will be allocated to H4
●	For Master's any year, he will be allocated to H5.

Input Format:
- A single line of input consisting of:
●	Gender as a single letter (F or M)
●	Programme (B or M) 
●	Course year. If the input to programme was B, then assume that the input for course year will be between 1 and 4, both inclusive, else the input will be between 1 and 3, both inclusive.

Output Format The allocated hostel. example: H1, H2, H3 etc.

Assumptions on Input The input values will always be valid
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts two characters and one integer as input",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for H1",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for H1",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for H2",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for H2",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for H3",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for H3",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for H4",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for H4",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Condition for H5",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly checks the condition for H5",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the two variables as char and one variable as integer",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly prints the output",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"train":1375}`; strict groups: `{"train":25}`.

Desk review: Not desk-reviewed: human research review needed.

### e0c9ca1346e7acd38e6d1d7f4c0961eba6dc825026f8ce90193e1189c3e3d6f3

**Write a program that takes two positive integers A and B as input, passes them to a function that computes the**
Strict candidates: 0; criteria: 10; complete coverage: 90; all labels valid: 118; complete descriptions: 118.

Original question:

```text
Write a program that takes two positive integers A and B as input, passes them to a function that computes the LCM, and finally prints the result in the main function.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is LCM calculated using GCD of numbers?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if the GCD of numbers is correctly calculated and was used to find the LCM of numbers",
        "Rating B": "if GCD is not used to calculate the LCM of numbers",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is LCM correctly implemented ?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if the least common factor is correctly calculated by using loop and conditional execution",
        "Rating B": "if least common factor is not calculated directly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is LCM function returning value to main function",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if LCM is returning value correctly to main function",
        "Rating B": "if LCM function is not returning value correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is a seperate function for LCM is called?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if a seperate function is written for LCM calculation",
        "Rating B": "if seperate function is not written or directly written in the main function",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is any standard library used to calculate LCM?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if standard library LCM function is not used",
        "Rating B": "if standard library LCM is  used",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1150}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### e5870a365794b5346bcd6c375711046048c26f2d322af5f8225ef5d17d461406

**Sieve of Eratosthenes**
Strict candidates: 123; criteria: 7; complete coverage: 155; all labels valid: 155; complete descriptions: 155.

Original question:

```text
Write a C++ program to find all prime numbers from 2 to n (n taken as input from the user) following the procedure given below:Create an array of consecutive integers from 2 through n: (2, 3, 4, ..., n).Initially, let p equal 2, the smallest prime number. Enumerate the multiples of p by counting in increments of p from 2p to n, and mark them in the array as non-prime (these will be 2p, 3p, 4p, ...; the p itself should not be marked). Find the smallest number in the array greater than p that is not marked. If there was no such number, stop. Otherwise, let p now be equal to this new number (which will be the next prime number), and repeat from step 3.When the algorithm terminates, the numbers remaining not marked in the array are all the primes below n. Your program should print out all prime numbers from 2 to n. You do not need to use functions in this task (you may if you wish to). 

Input Format - Integer n.
Output Format - Print out the prime numbers with a space in between. After every five prime numbers print a newline character for ease of reading. 

Constraints
n >= 2 and n <= 500
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Advance p to the non-marked number.",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "correctly advanced p",
        "Rating B": "not correctly advanced",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Ok Commented",
        "Rating C": "Poor or No Comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Creation of array of consecutive integers",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Done",
        "Rating B": "Not done",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "Nothing extra.",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Multiples of p marked in array as non-prime",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "correctly marked",
        "Rating B": "not correctly marked",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Output the non-marked numbers as prime",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "correctly printed",
        "Rating B": "not printed",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Variable Names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good Variable Names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor variable names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1085}`; strict groups: `{"test":123}`.

Desk review: Algorithm is explicit but below-n versus through-n wording needs boundary clarification; extra-quality criterion is discretionary.

### e9f1405ed1adbefaf7f4c1699c5dab66a6cabd491018ba1854efb42c95001428

**The problem statement is to find the root of the equation f(x) = x3 - 6x2 + 11x - 6 between x1 and x2 using th**
Strict candidates: 0; criteria: 10; complete coverage: 75; all labels valid: 75; complete descriptions: 75.

Original question:

```text
The problem statement is to find the root of the equation f(x) = x3 - 6x2 + 11x - 6 between x1 and x2 using the bisection method. The input is two high-precision floating-point values of type double representing x1 and x2 respectively. The output is the root of the equation correct up to 3 decimal places. The constraints are that -100 <= x1, x2 <= 100, and x1 < x2. The program should not print any general messages, but only the root of the equation correct up to 3 decimal places.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Is the bisection interval calculated between the correct numbers after each iteration",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The code identifies the correct interval where the root lies and iterates through that interval",
        "Rating B": "The code fails to identify the correct interval where the root lies",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the code correctly calculating bisection of two numbers",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The midpoint of the initial two numbers is calculated Correctly",
        "Rating B": "The midpoint is not calculated correctly or no formula is used to calculate the midpoint",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the loop used for iterations correctly breaking after a threshold",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The loop breaks after a certain threshold where no further iterations are required for the root calculation",
        "Rating B": "Wrong loop is used which continues infinitely or no loop is used",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the root getting correctly extracted from the final iteration of the loop",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The root is Correctly identified",
        "Rating B": "The root isn't correctly calculated or stored in a variable",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Program is correct",
        "Rating B": "Minor problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Reading Input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Reads Inputs",
        "Rating B": "Fails To Read Input",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":750}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### eafef541f8d66ebfb4f422ac05118dfeac93edde51db6a727c8d8d11a8f495bd

**Unique prime factors**
Strict candidates: 100; criteria: 6; complete coverage: 132; all labels valid: 132; complete descriptions: 132.

Original question:

```text
Write a C++ program to take a positive integer n as input from the user and print out its unique prime factors. For this, do the following: While n is divisible by 2, print the number 2 and divide n by 2. After that, the number is no longer even. While n is divisible by k=3, print the number 3 and divide n by 3. After k no longer divides n, increase k by 2 and repeat. 

Input Format - integer n
Output Format - All prime factors, each one printed on a new line. 

Constraints
n is a positive integer such that n>=2

Sample input and output
Input - 45
Output - 3 5
Explanation:45 can be expressed as 3x3x5 . Hence its prime factors are 3 and 5


Note:Do not write any C++ statements for printing general messages. For example, the following should NOT be present in your program:cout << "Enter a number:",cout << "The computed answer is", etc.cout should be used to print only the computed final output. In addition, do not print unnecessary spaces unless specified in the programThe solution file name should be an C_Q2.cpp
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Divisibility by k=2 checked and number reduced.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Fully Correct",
        "Rating B": "Just divisibility checked but number not reduced",
        "Rating C": "Totally wrong",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Divisibility by k=3 checked and number reduced.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Fully Correct",
        "Rating B": "Just divisibility checked but number not reduced",
        "Rating C": "Totally wrong",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "No Qualities",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "K repetitively incremeneted by 2 and divisibility by k is checked and number is reduced.",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully Correct",
        "Rating B": "Almost Correct",
        "Rating C": "Tried Something in somewhat right direction",
        "Rating D": "Code not there or totally wrong."
      }
    ]
  },
  {
    "criterion": "Quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented",
        "Rating B": "Okay Commented",
        "Rating C": "Poor or No Comment",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok variable names",
        "Rating C": "Poor variable names",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":792}`; strict groups: `{"test":100}`.

Desk review: Repeated-divisibility printing instructions can repeat factors despite the unique-factor target; output line wording and sample also differ.

### f0fc7dd1b365907830c8056a9fcbd064b0b50da2cd0e1e60d38e28f1c27262d8

**You are required to write a C++ program that prints a right-aligned pattern using the uppercase characters O a**
Strict candidates: 14; criteria: 7; complete coverage: 160; all labels valid: 160; complete descriptions: 160.

Original question:

```text
You are required to write a C++ program that prints a right-aligned pattern using the uppercase characters O and X.

Each row of the pattern must follow these rules:

1. The pattern consists of n rows.
2. The first row contains n characters, and each next row contains one less character than the previous row.
3. Every row must start with the character O.
4. The characters must alternate between O and X (O X O X ...).
5. The pattern must be right-aligned, meaning each row is preceded by spaces so that the last characters line up vertically.
6. There must be no spaces between O and X characters.
7. Only print the pattern. Do not print any extra messages, prompts, or labels.

Input:
An integer n representing the number of rows.

Output:
Print the right-aligned alternating pattern of O and X.

Example:

Input:
5

Output:
OXOXO
 OXOX
  OXO
   OX
    O

Important Notes:
- Do not print messages like "Enter a number" or "The output is".
- Use cout only to print the pattern.
- Do not hard-code the output.
- Do not add extra spaces except those needed for right alignment.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts an integer n as input",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable n and other variables as required",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Inner loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The inner loop is correctly coded to run i times",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "New line",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly adds a new line character for printing the pattern on n lines",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Outer loop",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "The outer loop is correctly coded to run n times",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Printing X or O",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints alternating characters of O and X",
        "Rating B": "Some issue\n",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Spaces",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prints the spaces before the pattern",
        "Rating B": "Some issue",
        "Rating C": "Major issue",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1120}`; strict groups: `{"test":14}`.

Desk review: Not desk-reviewed: human research review needed.

### f49579611c082ac666ef50e0fabfcbc9bd1288258ddb21d86c1f805318c39723

**You are tasked with creating a special numbering pattern for a triangular grid of side length n.**
Strict candidates: 0; criteria: 7; complete coverage: 131; all labels valid: 133; complete descriptions: 133.

Original question:

```text
You are tasked with creating a special numbering pattern for a triangular grid of side length n.

The triangle is formed using rows such that:
- The first row has n elements.
- The second row has n - 1 elements.
- The third row has n - 2 elements.
- ...
- The last row has 1 element.

Your job is to fill this triangular grid with integers starting from 01, following a unique diagonal numbering pattern.

Numbering Rules

1. Start from the top-left element of the triangle with 01.
2. Fill the numbers diagonally downward while moving to the right.
3. Each diagonal starts from the top row and moves down toward the bottom-left of the triangle.
4. Filling must stay within the valid triangular bounds.

Hint

In each row, the difference between two consecutive entries increases by 1 with each step. The same rule applies to each column.

Input

An integer n, representing the side length of the triangle.

Output

Print n lines.
The i-th line contains n - i + 1 integers corresponding to the i-th row of the triangle.

Assumptions on Input

1 <= n <= 13

Note

- Do not print any extra messages such as:
  cout << "Enter a number"
  cout << "The computed answer is"
- Use cout only to print the computed final output.
- Do not print unnecessary spaces.
- Do not hard-code the solution.
- If any test case passes by simply printing with cout and without logic, marks will not be awarded.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Accepting input",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly accepts an integer as input",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Declaration of variables",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "correctly declares the variable(s) as required\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loops through the number of columns",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly iterates over the loop for the number of columns\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Loops through the number of rows",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly iterates over the loop for the number of rows",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Prepend 0 incase of single digit number",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly prepends 0 if the number in the pattern is a single digit number\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Printing the number in the pattern",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Correctly calculates and prints the desired numbers in the pattern\n",
        "Rating B": "Some minor issue like incorrectly computes either the first number in the row or incrementing the number in the row\n",
        "Rating C": "Some issue in computing the numbers in the pattern\n",
        "Rating D": "Major issue. \n"
      }
    ]
  },
  {
    "criterion": "Space and New line",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Correctly adds a space between each number in the pattern and a new line chracter for printing the pattern on n lines\n",
        "Rating B": "Some issue. \n",
        "Rating C": "Major issue. \n",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":972}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### f7deb0fb79e48edc2c121243369da266044c54315267ca5ffde83ef6c6849795

**Integer palindrome without arrays**
Strict candidates: 86; criteria: 11; complete coverage: 136; all labels valid: 137; complete descriptions: 137.

Original question:

```text
Write a C++ program that takes a positive integer as input from the user and determines whether or not it is a palindrome. The program should print 1 if the number is a palindrome, otherwise print 0. The input number should be greater than 0 and should not begin with 0. The program should not use arrays.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Are the digits being correctly updated and utilised to calculate the number's reverse",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "The digits from last to first digit of the number are correctly added to the reversed number",
        "Rating B": "The update of the number's reverse isn't done correctly",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Array usage",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "No arrays used",
        "Rating B": "Arrays used",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is calculated reverse of the number correctly compared with the original number",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Comparison operation written Correctly.",
        "Rating B": "Comparison not done or wrongly done.",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is each digit of the original number correctly extracted",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Each digit is correctly extracted using modulo 10",
        "Rating B": "The digits are neither extracted correctly nor stored in the reverse fashion",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Is the loop iterated correctly for updating all digits of the number to the final number",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correct while or for loop which runs till the correct reversal happens and then terminates",
        "Rating B": "Wrong loop which runs for an incorrect number of times causing a different final number",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Reading Input datatype",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Correctly Reads an integer as input",
        "Rating B": "Fails To Read Input or reads a different datatype",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1535}`; strict groups: `{"test":86}`.

Desk review: Question is direct and forbids arrays; broad placeholder bonus/penalty rubric categories prevent immediate stand-alone categorical annotation.

### f955f10705b5d7cea2749dab4cccc360db09d5bcb4739d980222b48139ec3c79

**Write a C++ program to take the dimensions of a matrix (m,n) as input from the user. The program should then t**
Strict candidates: 0; criteria: 5; complete coverage: 178; all labels valid: 64; complete descriptions: 0.

Original question:

```text
Write a C++ program to take the dimensions of a matrix (m,n) as input from the user. The program should then take the matrix (let us call it A) itself as input from the user. Following this, the program should compute the product of the transpose of A with A (i.e. ATA of size n x n) and display the result. To accomplish this task, write a function of the form void compute_matrixtranspose_matrix_product (int A[][MAX], int m, int n, int ATA[][MAX]).

Constraints
n is a positive integer, m,n <= 8
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Eg Use of functions beyond what was instructed or any other nice quality",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Some extra nice qualities",
        "Rating B": "0",
        "Rating C": "0",
        "Rating D": "nothing extra"
      }
    ]
  },
  {
    "criterion": "Overall calculation is in the function.",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Function written as per given signature",
        "Rating B": "Function written but not as per signature, or some other partially wrong",
        "Rating C": "Not done in function",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Product calculation code (separate transpose matrix should not be created)",
    "variants": [
      {
        "No of Ratings": 4,
        "Rating A": "Fully corrrect",
        "Rating B": "Almost correct",
        "Rating C": "Tried something in somewhat right direction",
        "Rating D": "Code not there or totally wrong"
      }
    ]
  },
  {
    "criterion": "quality and number of comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well commented",
        "Rating B": "okay commented",
        "Rating C": "poor or no comments",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "good variable names",
        "Rating B": "ok variablenames",
        "Rating C": "poor naming of variables",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":890}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.

### fbc8b02fdda12a95dd179cdcfb754e2bcc49375c8a50ba4fdc93583b43427b30

**Write a program that takes as input two complex numbers and performs one of the following operations on them: **
Strict candidates: 0; criteria: 14; complete coverage: 131; all labels valid: 3; complete descriptions: 133.

Original question:

```text
Write a program that takes as input two complex numbers and performs one of the following operations on them: addition, subtraction, multiplication, or division. The output should be the result of the operation, with 3 digits after the decimal point. The input should be two pairs of floating-point numbers indicating the real and imaginary parts of the complex numbers, separated by spaces, followed by a letter indicating the operation to be performed. The output should be two space-separated numbers, with the real part followed by the imaginary part.
```

Original rubric definitions (all observed versions):

```json
[
  {
    "criterion": "Overall program correctness",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "\"Common requirements  of a Program are correct - i.e.\n \n- header (includes, using namespace, etc)\n- main syntax\n- variables declaration\n- overall syntax\"",
        "Rating B": "Problems are present in the code(eg: printing unnecessary strings, missing semicolons & braces, wrong/missing declarations, wrong header files)",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for extra marks to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Modularity, Extra Functions Defined, some corrective marks for failed testcases",
        "Rating B": "No reason for extra marks",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Placeholder for penalty to be given for any reason",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "Maximum penalty",
        "Rating B": "no penalty",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality and number of Comments",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Well Commented and Formatted",
        "Rating B": "Ok Commented or Ok Formatted",
        "Rating C": "Poor Comments and Formatting",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "Quality of variable names",
    "variants": [
      {
        "No of Ratings": 3,
        "Rating A": "Good variable names",
        "Rating B": "Ok Variable Names",
        "Rating C": "Poor Variable Names",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "if addition takes place if A is passed as input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if addition takes place correctly if A is passed as input argument",
        "Rating B": "if any other function executed other than addition",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "if division takes place if D is passed as input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if division takes place correctly if D is passed",
        "Rating B": "if any other function executed other than division",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "if multiplication takes place if M is passed as input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if multiplication takes place correctly if M is passed as an input argument",
        "Rating B": "if any other function executed other than multiplication",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is addition of complex numbers is correct implemented?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if addition of complex numbers is correctly written",
        "Rating B": "if the addition is not correctly written",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is division of complex numbers is correct implemented?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if division of complex numbers is correctly written",
        "Rating B": "if the division of complex numbers is not correctly written",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is multiplication of complex numbers is correct implemented?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if muliplication of complex numbers is correctly written",
        "Rating B": "if the multiplication function is not correctly written",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is subtraction of complex numbers is correct implemented?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if subtraction function of complex numbers is correctly written",
        "Rating B": "if the subtraction function is not correctly written",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is subtraction taking place if S is passed as input",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if subtraction is taking place correctly if S is passed as input argument",
        "Rating B": "if any other function executed other than subtraction",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  },
  {
    "criterion": "is the code checking whether the real and imaginary parts are zero or not for division operation?",
    "variants": [
      {
        "No of Ratings": 2,
        "Rating A": "if the code submission is checking the above case",
        "Rating B": "if the code submission is not checking",
        "Rating C": "0",
        "Rating D": "0"
      }
    ]
  }
]
```

Split row counts: `{"test":1860}`; strict groups: `{}`.

Desk review: Not desk-reviewed: human research review needed.
