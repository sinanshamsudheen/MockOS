#include <iostream>
#include <string>

// TODO: implement. Return true if the brackets are balanced and properly nested.
// A stack of open brackets runs in O(n). The empty string is valid.
bool solve(const std::string& s) {
    (void)s;
    return false;
}

int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string s;
    std::getline(std::cin, s);
    if (!s.empty() && s.back() == '\r') {
        s.pop_back();
    }
    std::cout << (solve(s) ? "true" : "false") << "\n";
    return 0;
}
