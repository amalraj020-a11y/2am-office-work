// Problem: Solve Me First
// Source: https://www.hackerrank.com/challenges/solve-me-first/problem
// Language: C++11
// Time: O(1) | Space: O(1)

#include <iostream>
using namespace std;

int solveMeFirst(int a, int b) {
    return a + b;
}

int main() {
    int num1, num2;
    cin >> num1 >> num2;
    cout << solveMeFirst(num1, num2);
    return 0;
}
