// Problem: Simple Array Sum
// Source: https://www.hackerrank.com/challenges/simple-array-sum/problem
// Language: C++11
// Approach: accumulate the array in one pass.
// Time: O(n) | Space: O(1)

#include <iostream>
#include <vector>
using namespace std;

int simpleArraySum(const vector<int>& values) {
    int total = 0;
    for (int value : values) total += value;
    return total;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);

    int n;
    if (!(cin >> n)) return 0;
    vector<int> values(n);
    for (int& value : values) cin >> value;
    cout << simpleArraySum(values) << '\n';
    return 0;
}

