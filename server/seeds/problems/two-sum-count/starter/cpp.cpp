#include <iostream>
#include <vector>

// TODO: implement. Count index pairs i < j with values[i] + values[j] == target.
// A hash map of values seen so far runs in O(n).
long long solve(long long target, const std::vector<long long>& values) {
    (void)target;
    (void)values;
    return 0;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    int n = 0;
    long long target = 0;
    std::cin >> n >> target;
    std::vector<long long> values(n);
    for (auto& value : values) {
        std::cin >> value;
    }
    std::cout << solve(target, values) << "\n";
    return 0;
}
