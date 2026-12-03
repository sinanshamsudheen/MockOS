#include <iostream>
#include <vector>

// TODO: implement. Return the maximum sum of a non-empty contiguous subarray.
// Kadane's algorithm runs in O(n).
long long solve(const std::vector<long long>& values) {
    (void)values;
    return 0;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n = 0;
    std::cin >> n;
    std::vector<long long> values(n);
    for (auto& value : values) {
        std::cin >> value;
    }
    std::cout << solve(values) << "\n";
    return 0;
}
