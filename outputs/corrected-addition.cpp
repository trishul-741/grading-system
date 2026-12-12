#include <iostream>

int add(int a, int b) {
    return a + b;
}

int main() {
    int first, second;
    if (!(std::cin >> first >> second)) {
        return 1;
    }
    std::cout << add(first, second) << '\n';
    return 0;
}
