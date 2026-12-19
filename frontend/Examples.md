##Example 1
#Problem Statement 

You are given an integer array height of length n. There are n vertical lines drawn such that the two endpoints of the ith line are (i, 0) and (i, height[i]).

Find two lines that together with the x-axis form a container, such that the container contains the most water.

Return the maximum amount of water a container can store.

Notice that you may not slant the container.

#Constraints:
n == height.length
2 <= n <= 100000
0 <= height[i] <= 10000

#Input Format
- The first line contains an integer n, representing the number of vertical lines.
- The second line contains n space-separated integers representing the heights of the vertical lines.

#Output Format
Print a single integer representing the maximum amount of water that can be stored between any two vertical lines.

#Input 
[1,8,6,2,5,4,8,3,7]
Output
49

#Input
[1,1]
Output
1

#Rubric
1. 
Functional Correctness
Test
Verify that the program correctly calculates the maximum amount of water that can be stored between any two vertical lines. The program must return the maximum possible area for standard input arrays containing varying heights.
3 30%

2. 
Complex Input Handling
Test
Verify that the program correctly handles strictly increasing heights, strictly decreasing heights, identical heights, alternating heights and irregular height distributions. The program must identify the optimal pair of lines regardless of their positions
2 20%

3. 
Edge Case Handling
Test
Verify that the program correctly handles the minimum array size of two elements, arrays containing zero heights, arrays with all zero heights, maximum permitted height values and maximum-length input arrays without runtime errors or exceeding execution limits.
1 10%

4. 
Algorithm Design and Logic
LLM
Evaluate whether the algorithm correctly calculates the container area using the minimum of the selected heights multiplied by the distance between them. Assess the correctness of pair selection, maximum area tracking, index management and termination conditions. Accept the two-pointer approach or any other logically correct algorithm. Award 2 marks for complete and correct logic, 1 mark for a substantially correct approach with logical errors, and 0 marks for incorrect or missing logic.
2 20%

5. 
Time and Space Complexity
LLM
Evaluate the computational efficiency of the implemented algorithm. Award 1 mark for O(n) or better time complexity and O(1) auxiliary space complexity. Award 0.5 marks for a logically correct but less efficient approach, such as O(n log n) or O(n²) time complexity, or unnecessary auxiliary space usage. Award 0 marks for approaches with worse than quadratic time complexity or excessive auxiliary memory consumption.
1 10%

6. 
Code Quality and Readability
LLM
Evaluate code readability, consistent indentation, understandable variable usage, appropriate control structures, function organization and avoidance of unnecessary code duplication. Award 1 mark for clear and well-structured code, 0.5 marks for understandable code with minor quality issues, and 0 marks for poorly structured or substantially unreadable code. Do not penalize short variable names or the absence of comments alone.
1 10%

#Test Cases
1 8 6 2 5 4 8 3 7
49

1 2 4 3
4

1 2 3 4 5
6

5 4 3 2 1
6

5 5 5 5 5
20

1 10 1 10 1
20

10 1 1 1 10
40

1 1 
1

0 0 
0

0 5 0
0

10000 0 10000
20000




Solution:

#include <iostream>
#include <vector>
#include <algorithm>
using namespace std;

class Solution {
public:
    int maxArea(vector<int>& height) {
        int l = 0, r = height.size() - 1;
        int ans = 0;

        while(l < r) {
            int h = min(height[l], height[r]);
            int w = r - l;

            ans = max(ans, h * w);

            if(height[l] < height[r]) {
                l++;
            } else {
                r--;
            }
        }

        return ans;
    }
};

int main() {
    int n;
    cin >> n;

    vector<int> height(n);

    for(int i = 0; i < n; i++) {
        cin >> height[i];
    }

    Solution obj;
    cout << obj.maxArea(height) << endl;

    return 0;
}